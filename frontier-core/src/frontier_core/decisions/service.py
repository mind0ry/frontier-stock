"""투자 판단 로직: 제안(권한·멱등·시장 자료 스냅샷) → 독립 리스크 검토(제안자와 다른 risk:review 권한자)
→ 모의 주문 실행(analytics paper 또는 execution 서비스,
후자는 orders.py).

MASTER_PROMPT §8: 다수 AI 합의가 독립 검증을 대체하지 않으며, 실제 주문은 execution 서비스에서만 한다.
paper는 analytics가 다음 장 시가로 체결하며 worker가 결과를 확인하고, execution 모드는 주문 의도만 보낸다.
"""

import hashlib
import json
import logging
import uuid
from collections.abc import Mapping
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation

from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from frontier_core.clients.analytics import AnalyticsClient, AnalyticsClientError
from frontier_core.clients.execution import ExecutionClient
from frontier_core.decisions import orders
from frontier_core.decisions.knowledge import classify
from frontier_core.decisions.models import Decision
from frontier_core.decisions.schemas import ORDER_ACTIONS, DecisionCreate, DecisionReview
from frontier_core.employees.service import get_active_employee, has_permission
from frontier_core.errors import Conflict, DomainError, NotFound, UpstreamError
from frontier_core.policies import service as policies
from frontier_core.tasks.models import Task

logger = logging.getLogger(__name__)

PROPOSE_PERMISSION = "decision:propose"
REVIEW_PERMISSION = "risk:review"


class Forbidden(DomainError):
    status_code = 403
    code = "forbidden"


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _fingerprint(data: DecisionCreate) -> str:
    body = data.model_dump(mode="json")
    if body["execution_account_id"] is None:
        # 이 필드가 생기기 전에 저장된 요청과 지문이 같도록 뺀다
        del body["execution_account_id"]
    return hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()


def build(
    data: DecisionCreate, snapshot: dict, as_of: datetime | None = None, idempotency_key: str | None = None,
    trace_id: str | None = None, model: str | None = None, knowledge: str | None = None,
) -> Decision:
    """검증된 요청과 판단 당시 시장 자료로 저장할 판단을 만든다 (저장은 호출자)."""
    return Decision(
        id=uuid.uuid4(),
        employee_id=data.employee_id,
        instrument_id=data.instrument_id,
        action=data.action,
        quantity=data.quantity,
        rationale=data.rationale,
        evidence=data.evidence,
        confidence=data.confidence,
        mode=data.mode,
        paper_account_id=str(data.paper_account_id) if data.paper_account_id else None,
        execution_account_id=str(data.execution_account_id) if data.execution_account_id else None,
        status="proposed" if data.action in ORDER_ACTIONS else "recorded",
        task_id=data.task_id,
        context_snapshot=snapshot,
        execution={},
        idempotency_key=idempotency_key,
        request_hash=_fingerprint(data),
        trace_id=trace_id,
        as_of=as_of,
        model=model,
        knowledge=knowledge,
    )


async def propose(
    session: AsyncSession,
    data: DecisionCreate,
    analytics: AnalyticsClient | None,
    include_synthetic: bool,
    idempotency_key: str | None = None,
    trace_id: str | None = None,
    cutoffs: Mapping[str, date] | None = None,
) -> tuple[Decision, bool]:
    fingerprint = _fingerprint(data)
    if idempotency_key:
        existing = await session.scalar(select(Decision).where(Decision.idempotency_key == idempotency_key))
        if existing is not None:
            if existing.request_hash != fingerprint:
                raise Conflict("Idempotency-Key was used with a different request")
            return existing, False
    employee = await get_active_employee(session, data.employee_id)
    if not has_permission(employee, PROPOSE_PERMISSION):
        raise Forbidden(f"{data.employee_id} lacks {PROPOSE_PERMISSION}")
    task = await session.get(Task, data.task_id) if data.task_id else None
    if data.task_id and task is None:
        raise NotFound(f"task {data.task_id} not found")
    as_of = task.as_of if task and task.run_mode == "replay" else None
    if as_of is not None and data.mode != "paper":
        raise Forbidden("replay decisions can only use paper replay accounts")

    snapshot: dict = {"status": "disabled"}
    if analytics is not None:
        try:
            snapshot = {"status": "ok", "data": await analytics.market_context(
                data.instrument_id, as_of.isoformat() if as_of else None, include_synthetic=include_synthetic,
                request_id=trace_id,
            )}
        except AnalyticsClientError as exc:
            # 시장 자료를 못 받아도 판단 기록은 남기되, 스냅샷 부재를 명시한다.
            snapshot = {"status": "unavailable", "error": str(exc)[:300]}

    model = task.result_meta.get("model") if task else None
    decision = build(data, snapshot, as_of, idempotency_key, trace_id, model, classify(model, as_of, cutoffs or {}))
    session.add(decision)
    await session.commit()
    await session.refresh(decision)
    return decision, True


async def get_decision(session: AsyncSession, decision_id: uuid.UUID) -> Decision:
    decision = await session.get(Decision, decision_id)
    if decision is None:
        raise NotFound(f"decision {decision_id} not found")
    return decision


async def list_decisions(
    session: AsyncSession, status: str | None = None, instrument_id: str | None = None, limit: int = 50
) -> list[Decision]:
    query = select(Decision).order_by(Decision.created_at.desc()).limit(limit)
    if status:
        query = query.where(Decision.status == status)
    if instrument_id:
        query = query.where(Decision.instrument_id == instrument_id)
    return list(await session.scalars(query))


async def review(
    session: AsyncSession, decision_id: uuid.UUID, data: DecisionReview, execution: ExecutionClient | None = None,
    trace_id: str | None = None,
) -> Decision:
    decision = await session.get(Decision, decision_id, with_for_update=True)
    if decision is None:
        raise NotFound(f"decision {decision_id} not found")
    if decision.status != "proposed":
        raise Conflict(f"decision is {decision.status}, only proposed can be reviewed")
    reviewer = await get_active_employee(session, data.reviewer_id)
    if not has_permission(reviewer, REVIEW_PERMISSION):
        raise Forbidden(f"{data.reviewer_id} lacks {REVIEW_PERMISSION}")
    if reviewer.id == decision.employee_id:
        raise Forbidden("reviewer must be independent of the proposer")
    if data.approve and decision.mode == "execution":
        decision.execution = await orders.terms_for_approval(decision, execution, trace_id)
    decision.status = "approved" if data.approve else "rejected"
    decision.reviewer_id, decision.review_note, decision.reviewed_at = reviewer.id, data.note, _now()
    await session.commit()
    await session.refresh(decision)
    return decision


async def _order_delay(session: AsyncSession, decision: Decision) -> int:
    """판단에 걸린 시간(초): AI 업무 시작(업무가 없으면 판단 저장)부터 주문까지. 검토·승인 시간을 포함한다.

    과거 재생은 검토를 몰아서 하므로 AI 업무에 걸린 시간만 센다. 다시 계산해도 같은 값이라 주문 요청이 바뀌지 않는다.
    """
    task = await session.get(Task, decision.task_id) if decision.task_id else None
    started = task.started_at if task and task.started_at else decision.created_at
    ended = decision.executed_at if decision.as_of is None else (task.finished_at if task else None) or decision.created_at
    return max(0, int((ended - started).total_seconds()))


async def refresh_pending(session: AsyncSession, analytics: AnalyticsClient, limit: int = 100) -> dict[str, int]:
    """다음 장 시가를 기다리는 모의 주문의 결과를 확인한다. 반환: 확인 뒤 상태별 건수."""
    ids = list(await session.scalars(
        select(Decision.id).where(Decision.mode == "paper", or_(
            Decision.status == "submitted",
            # 자동 승인된 재생 판단이 실행 직전에 끊긴 경우
            and_(Decision.status == "approved", Decision.as_of.is_not(None), Decision.reviewer_id.is_(None))))
        # 재생 판단은 시계를 옮길 때까지 오래 기다릴 수 있으므로 실시간 판단을 먼저 확인한다
        .order_by(Decision.as_of.is_not(None), Decision.executed_at).limit(limit)))
    counts: dict[str, int] = {}
    for decision_id in ids:
        try:
            decision = await execute(session, decision_id, analytics)
        except UpstreamError as exc:
            await session.rollback()
            logger.warning("paper order check stopped: %s", exc.message)
            break
        except Conflict:
            # 확인하는 사이 다른 요청이 결과를 반영했다
            await session.rollback()
            continue
        counts[decision.status] = counts.get(decision.status, 0) + 1
    return counts


async def execute(
    session: AsyncSession, decision_id: uuid.UUID, analytics: AnalyticsClient | None,
    execution: ExecutionClient | None = None, trace_id: str | None = None,
) -> Decision:
    """승인된 판단을 모의 주문으로 실행한다. 같은 판단은 Idempotency-Key(decision:<id>)로 한 번만 체결된다."""
    decision = await session.get(Decision, decision_id, with_for_update=True)
    if decision is None:
        raise NotFound(f"decision {decision_id} not found")
    if decision.mode == "execution":
        # submitted를 다시 실행하면 새 주문 없이 현재 상태만 받아 온다
        if decision.status not in ("approved", "submitted"):
            raise Conflict(f"decision is {decision.status}, only approved or submitted can be executed")
        await orders.submit(session, decision, execution, trace_id)
        decision.executed_at = _now()
        await session.commit()
        await session.refresh(decision)
        return decision
    pending = decision.status == "submitted"
    if decision.status not in ("approved", "execution_failed", "submitted"):
        raise Conflict(f"decision is {decision.status}, only approved can be executed")
    if decision.mode != "paper":
        raise Forbidden("only paper mode is allowed")
    if analytics is None:
        raise UpstreamError("analytics client is not configured")
    side = ORDER_ACTIONS[decision.action]
    # CEO가 활성화한 risk.paper 정책이 있으면 판단 당시 시장 자료의 종가로 주문 금액 한도를 검사한다 (매도는 위험 감소라 검사 제외).
    if side == "buy" and not pending:
        snapshot = decision.context_snapshot.get("data") or {}
        try:
            price = Decimal(str(snapshot["indicators"]["close"])) if snapshot.get("indicators", {}).get("close") else None
        except (InvalidOperation, ValueError):
            price = None
        policy = await policies.get_active(session, policies.RISK_PAPER)
        violation = policies.check_paper_order(policy, decision.quantity, price, snapshot.get("currency"))
        if violation:
            decision.status = "execution_failed"
            decision.execution = {"error": violation, "policy": f"{policy.key} v{policy.version}"}
            await session.commit()
            await session.refresh(decision)
            return decision
    if not pending:
        decision.executed_at = _now()
        delay = await _order_delay(session, decision)
    else:
        delay = decision.execution.get("order_delay_seconds", 0)
    order_as_of = (decision.as_of + timedelta(seconds=delay)).isoformat() if decision.as_of else None
    try:
        order = await analytics.place_paper_order(
            decision.paper_account_id, decision.instrument_id, side, decision.quantity,
            idempotency_key=f"decision:{decision.id}", client_ref=f"decision:{decision.id}", request_id=trace_id,
            as_of=order_as_of,
        )
    except AnalyticsClientError as exc:
        if pending:
            # 이미 접수된 주문이다. 조회 실패를 주문 실패로 기록하지 않는다
            raise UpstreamError(f"{exc}; the order is still pending") from exc
        decision.status = "execution_failed"
        decision.execution = {"error": str(exc)[:500], "status_code": exc.status_code}
        await session.commit()
        await session.refresh(decision)
        return decision
    decision.execution = {
        "order_delay_seconds": delay,
        "paper_order_id": order.get("id"),
        "order_status": order.get("status"),
        "filled_quantity": order.get("filled_quantity"),
        "fill_price": order.get("fill_price"),
        "reject_reason": order.get("reject_reason"),
        "price_date": order.get("price_date"),
        "reference_price": order.get("reference_price"),
        "reference_date": order.get("reference_date"),
    }
    # 거래량이 모자라 일부만 체결돼도 보유가 바뀌었으므로 실행된 것으로 본다
    decision.status = {"pending": "submitted", "filled": "executed", "partially_filled": "executed"}.get(
        order.get("status"), "execution_failed")
    await session.commit()
    await session.refresh(decision)
    return decision
