"""AI 답변을 투자 판단 제안으로 바꾼다: 계좌 상태와 시장 자료를 붙여 묻고, 형식·근거를 검증하고, 수량은 코드가 계산한다.

제안(proposed)까지만 만든다. 실시간 판단은 독립 검토를 거쳐야 실행된다. 과거 재생 연습 계좌만 자동 실행을 허용한다(가상 돈, 가상 시각).
"""

import logging
import uuid
from collections.abc import Mapping
from datetime import date, datetime, timedelta, timezone
from decimal import ROUND_DOWN, Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy.ext.asyncio import AsyncSession

from frontier_core.clients.analytics import AnalyticsClient, AnalyticsClientError
from frontier_core.context.market_context import fetch_news_lines
from frontier_core.decisions import service
from frontier_core.decisions.knowledge import classify
from frontier_core.decisions.models import DecisionRoute
from frontier_core.decisions.schemas import DecisionCreate
from frontier_core.errors import Conflict, DomainError, NotFound, UpstreamError
from frontier_core.tasks.models import Task
from frontier_core.tasks.structured import InvalidAnswer, Prepared, parse_json

logger = logging.getLogger(__name__)

# 시가가 최근 종가보다 오를 수 있어 매수 수량을 잡을 때 두는 여유
PRICE_BUFFER = Decimal("1.02")
# 재생 계좌의 시계가 업무의 가상 시각보다 이만큼 넘게 앞서 있으면 이미 지나간 업무다
CLOCK_TOLERANCE = timedelta(hours=12)
# 판단에 붙일 최근 뉴스·공시
NEWS_AGE = timedelta(days=14)
NEWS_LIMIT = 10
AUTO_NOTE = "과거 재생 연습 계좌의 자동 실행 규칙으로 승인 (검토자 없음)"

FORMAT_GUIDE = """\

답변은 아래 형식의 JSON 객체 하나만 쓴다. 다른 글은 쓰지 마라.
{"action": "BUY|ADD|HOLD|SELL|WAIT", "size_percent": 숫자 또는 null, "confidence": 0~1, \
"rationale": "판단 이유와 무엇이 틀리면 판단을 바꿀지", \
"evidence": [{"ref": "R1", "note": "이 자료가 뜻하는 것"}]}
- size_percent: BUY·ADD는 계좌 평가액 중 이번에 살 비율(%), SELL은 보유 수량 중 팔 비율(%). HOLD·WAIT는 null.
- evidence의 ref에는 위에 [R1], [M1]처럼 번호가 붙은 자료만 쓴다. BUY·ADD·SELL은 1개 이상 필요하다.
- 근거가 부족하면 WAIT가 정상적인 답이다."""


class EvidenceRef(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ref: str = Field(pattern=r"^[RM]\d{1,3}$")
    note: str = Field(min_length=1, max_length=1000)


class DecisionAnswer(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: Literal["BUY", "ADD", "HOLD", "SELL", "WAIT"]
    size_percent: Decimal | None = Field(default=None, gt=0, le=100)
    confidence: Decimal = Field(ge=0, le=1, decimal_places=3)
    rationale: str = Field(min_length=1, max_length=5000)
    evidence: list[EvidenceRef] = Field(max_length=20)

    @model_validator(mode="after")
    def _order_needs_size_and_evidence(self):
        if self.action in ("HOLD", "WAIT"):
            if self.size_percent is not None:
                raise ValueError(f"{self.action} must have size_percent null")
        elif self.size_percent is None or not self.evidence:
            raise ValueError(f"{self.action} requires size_percent and evidence")
        return self


def _upstream(exc: AnalyticsClientError) -> DomainError:
    if exc.status_code == 404:
        return NotFound("instrument or paper account not found")
    if exc.status_code and 400 <= exc.status_code < 500:
        return Conflict(str(exc)[:300])
    return UpstreamError(str(exc)[:300])


def order_quantity(answer: DecisionAnswer, price: Decimal, equity: Decimal, cash: Decimal, held: int) -> int | None:
    """AI가 정한 비율을 주식 수로 바꾼다. 현금과 보유 수량을 넘지 않는다."""
    if answer.action in ("HOLD", "WAIT"):
        return None
    share = answer.size_percent / 100
    if answer.action == "SELL":
        if held <= 0:
            raise InvalidAnswer("SELL is not possible: no position")
        return max(1, int((held * share).to_integral_value(ROUND_DOWN)))
    quantity = int((min(equity * share, cash) / (price * PRICE_BUFFER)).to_integral_value(ROUND_DOWN))
    if quantity <= 0:
        raise InvalidAnswer("size is smaller than one share or there is not enough cash", final=True)
    return quantity


def signal_line(signal: dict[str, Any]) -> str:
    """정량+AI 계좌에만 붙이는 규칙 신호. AI 단독 계좌와 다른 점은 이 한 줄이다."""
    target = ("새 주문을 쉬고 기존 보유를 유지" if signal["signal"] is None else
              f"목표 비중 {Decimal(signal['signal']) / signal['instruments'] * 100:.1f}%")
    return (f"[정량 신호] {signal['instrument_id']} 규칙 전략 {signal['strategy']}: {target} "
            f"(기준 일봉: {signal['as_of_trade_date']}, 출처: {signal['data_source']}, 규칙으로 계산한 값이며 따를 의무는 없다)")


async def prepare(
    session: AsyncSession, task: Task, analytics: AnalyticsClient | None, include_synthetic: bool,
    cutoffs: Mapping[str, date],
) -> Prepared:
    if analytics is None:
        raise UpstreamError("analytics client is not configured")
    instrument_id, account_id = task.params["instrument_id"], task.params["paper_account_id"]
    replay = task.run_mode == "replay"
    try:
        account = await (analytics.advance_replay(account_id, task.as_of.isoformat(), task.trace_id) if replay
                         else analytics.paper_account(account_id, task.trace_id))
        clock = account["replay_clock"]
        if (clock is not None) != replay:
            raise Conflict("replay tasks need a replay account and normal tasks need a normal account")
        if replay and datetime.fromisoformat(clock) - task.as_of > CLOCK_TOLERANCE:
            # 지나간 시점에서는 그때의 계좌 상태를 알 수 없고 주문도 거절된다
            raise Conflict(f"replay clock already passed this task: {clock}")
        snapshot = await analytics.market_context(
            instrument_id, task.as_of.isoformat() if replay else None, include_synthetic, task.trace_id,
            task.params.get("data_source"))
        signal = (await analytics.strategy_signal(task.params["signal_account_id"], instrument_id, task.as_of.isoformat(), task.trace_id)
                  if task.params.get("signal_account_id") else None)
        waiting = [o for o in await analytics.paper_orders(account_id, task.trace_id) if o["status"] == "pending"]
    except AnalyticsClientError as exc:
        raise _upstream(exc) from exc
    if account["currency"] != snapshot["currency"]:
        raise Conflict(f"account currency {account['currency']} does not match {instrument_id}")
    close = (snapshot.get("indicators") or {}).get("close")
    if not close:
        raise Conflict("no market price for this instrument")
    price, equity = Decimal(str(close)), Decimal(account["equity"])
    # 아직 체결되지 않은 매수에 쓸 현금과 출금 예정 금액은 남겨 둔다
    reserved = sum((Decimal(o["reference_price"]) * o["quantity"] * PRICE_BUFFER for o in waiting if o["side"] == "buy"), Decimal(0))
    selling = sum(o["quantity"] for o in waiting if o["side"] == "sell" and o["instrument_id"] == instrument_id)
    cash = max(Decimal(0), Decimal(account["cash"]) - reserved - Decimal(account.get("reserved_cash") or 0))
    position = next((p for p in account["positions"] if p["instrument_id"] == instrument_id), None)
    held = max(0, (position["quantity"] if position else 0) - selling)

    references = [
        f"[모의 계좌] 평가액 {equity:,.0f} {account['currency']}, 쓸 수 있는 현금 {cash:,.0f} {account['currency']}, "
        f"{instrument_id} 보유 {held:,}주"
        + (f"(평균 {Decimal(position['avg_price']):,.2f})" if position else "")
        + f", 다른 보유 종목 {sum(p['instrument_id'] != instrument_id for p in account['positions'])}개, 체결 대기 주문 {len(waiting)}건"
    ]
    if signal is not None:
        references.append(signal_line(signal))
    since = (task.as_of or datetime.now(timezone.utc)) - NEWS_AGE
    try:
        references += await fetch_news_lines(analytics, instrument_id, task.as_of, include_synthetic, NEWS_LIMIT, since, task.trace_id)
    except (AnalyticsClientError, KeyError, TypeError, ValueError) as exc:
        # 뉴스가 없어도 판단은 할 수 있다
        logger.warning("news unavailable for task %s: %s", task.id, type(exc).__name__)
    if task.parent_id and (parent := await session.get(Task, task.parent_id)) and parent.result:
        references.append(f"[동료 분석] {parent.employee_id}: {parent.result[:4000]}")

    def parse(content: str, sources: dict[str, str]) -> tuple[DecisionAnswer, int | None, dict[str, str]]:
        answer = parse_json(content, DecisionAnswer)
        if unknown := sorted({e.ref for e in answer.evidence} - set(sources)):
            raise InvalidAnswer(f"evidence refers to missing sources: {', '.join(unknown)}")
        return answer, order_quantity(answer, price, equity, cash, held), sources

    async def save(session: AsyncSession, task: Task, parsed: tuple[DecisionAnswer, int | None, dict[str, str]],
                   meta: dict[str, Any]) -> None:
        answer, quantity, sources = parsed
        action = answer.action
        if action in ("BUY", "ADD"):
            action = "ADD" if held else "BUY"
        data = DecisionCreate(
            employee_id=task.employee_id, instrument_id=instrument_id, action=action, quantity=quantity,
            rationale=answer.rationale, confidence=answer.confidence, paper_account_id=uuid.UUID(account_id), task_id=task.id,
            evidence=[{"type": "memory" if e.ref.startswith("M") else "reference", "ref": e.ref,
                       "value": sources[e.ref][:500], "note": e.note} for e in answer.evidence])
        decision = service.build(data, {"status": "ok", "data": snapshot}, task.as_of, idempotency_key=f"task:{task.id}",
                                 trace_id=task.trace_id, model=meta["model"],
                                 knowledge=classify(meta["model"], task.as_of, cutoffs))
        route = await session.get(DecisionRoute, account_id)
        if decision.status == "proposed" and replay and route is not None and route.enabled and route.auto_execute:
            decision.status, decision.review_note = "approved", AUTO_NOTE
            decision.reviewed_at = datetime.now(timezone.utc)
        session.add(decision)
        await session.flush()
        task.result_meta = {**task.result_meta, "decision_id": str(decision.id)}

    async def after_commit(session: AsyncSession, task: Task) -> None:
        decision = await service.get_decision(session, uuid.UUID(task.result_meta["decision_id"]))
        if decision.status == "approved":
            await service.execute(session, decision.id, analytics, trace_id=task.trace_id)

    return Prepared("decision", FORMAT_GUIDE, parse, save, references, gather_context=True, after_commit=after_commit)
