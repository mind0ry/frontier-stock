"""판단 평가 실행·조회: 기간이 지난 판단을 analytics 과거 시점 가격으로 평가해 저장하고 직원별로 집계한다.

거절된 판단도 평가한다(검토자의 거절이 옳았는지 보기 위해). 가격이 아직 수집되지 않았으면 다음 실행에서 다시 시도하고,
목표 시각 후 GIVE_UP_AFTER가 지나도 없으면 no_data로 끝낸다.
"""

import logging
import uuid
from collections.abc import Sequence
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import exists, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from frontier_core.clients.analytics import AnalyticsClient, AnalyticsClientError
from frontier_core.decisions.models import Decision
from frontier_core.evaluation.models import DecisionEvaluation
from frontier_core.evaluation.rules import (
    BENCHMARKS,
    Quote,
    Scored,
    market_return,
    parse_quote,
    rebase,
    score,
    summarize,
    usable_later_quote,
)

logger = logging.getLogger(__name__)

HORIZONS = (7, 30)
GIVE_UP_AFTER = timedelta(days=14)


async def _market(
    analytics: AnalyticsClient, decision: Decision, target: datetime, base: Quote, later: Quote
) -> dict[str, Any]:
    """시장 기준 ETF 비교. 구할 수 없으면 비워 두고 판단 평가는 그대로 저장한다."""
    benchmark = BENCHMARKS.get(decision.instrument_id.partition(":")[0])
    if benchmark is None or base.synthetic:
        return {}
    try:
        start = await analytics.market_context(benchmark, as_of=(decision.as_of or decision.created_at).isoformat(),
                                               include_synthetic=False)
        end = await analytics.market_context(benchmark, as_of=target.isoformat(), include_synthetic=False)
    except AnalyticsClientError as exc:
        if exc.status_code != 404:
            raise
        return {}
    change = market_return(base, later, start, end)
    return {} if change is None else {"benchmark_id": benchmark, "market_return": change}


async def _outcome(
    analytics: AnalyticsClient, decision: Decision, target: datetime, allow_synthetic: bool, now: datetime
) -> dict[str, Any] | None:
    """저장할 값. 아직 평가할 수 없으면 None. analytics 장애는 AnalyticsClientError로 올린다."""
    base = parse_quote((decision.context_snapshot or {}).get("data"))
    if base is None:
        return {"status": "no_data", "note": "no price in decision snapshot"}
    known = {"base_close": base.close, "base_date": base.trade_date, "data_source": base.source, "synthetic": base.synthetic}
    if base.synthetic and not allow_synthetic:
        return {"status": "no_data", "note": "synthetic data is disabled", **known}
    try:
        context = await analytics.market_context(
            decision.instrument_id, as_of=target.isoformat(), include_synthetic=base.synthetic
        )
    except AnalyticsClientError as exc:
        if exc.status_code != 404:
            raise
        return {"status": "no_data", "note": "instrument not found", **known}
    later = usable_later_quote(base, context)
    if later is None:
        if now < target + GIVE_UP_AFTER:
            return None
        return {"status": "no_data", "note": "no later price from the same source", **known}
    change, hit = score(decision.action, rebase(base, later, context.get("price_adjustments")), later)
    return {"status": "evaluated", "eval_close": later.close, "eval_date": later.trade_date, "price_return": change,
            "hit": hit, **await _market(analytics, decision, target, base, later), **known}


async def evaluate_due(
    session: AsyncSession, analytics: AnalyticsClient, allow_synthetic: bool, now: datetime | None = None,
    horizons: Sequence[int] = HORIZONS, limit: int = 100,
) -> dict[str, int]:
    """기간이 지났고 아직 평가하지 않은 판단을 평가한다. 반환: 결과별 건수."""
    now = now or datetime.now(timezone.utc)
    # 과거 재생 판단은 가상 시각부터 기간을 센다
    decided_at = func.coalesce(Decision.as_of, Decision.created_at)
    counts = {"evaluated": 0, "no_data": 0, "pending": 0}
    for horizon in horizons:
        done = exists().where(DecisionEvaluation.decision_id == Decision.id, DecisionEvaluation.horizon_days == horizon)
        decisions = (await session.scalars(
            select(Decision)
            .where(decided_at <= now - timedelta(days=horizon), ~done)
            .order_by(decided_at)
            .limit(limit)
        )).all()
        for decision in decisions:
            target = (decision.as_of or decision.created_at) + timedelta(days=horizon)
            try:
                values = await _outcome(analytics, decision, target, allow_synthetic, now)
            except AnalyticsClientError as exc:
                # 서비스 장애: 여기까지 저장하고 다음 실행에서 이어 간다.
                logger.warning("decision evaluation stopped: %s", exc)
                await session.commit()
                return counts
            if values is None:
                counts["pending"] += 1
                continue
            # API와 worker가 동시에 평가해도 한 건만 남는다.
            await session.execute(
                insert(DecisionEvaluation)
                .values(id=uuid.uuid4(), decision_id=decision.id, horizon_days=horizon, **values)
                .on_conflict_do_nothing(constraint="uq_decision_evaluations_horizon")
            )
            counts[values["status"]] += 1
    await session.commit()
    return counts


async def list_evaluations(
    session: AsyncSession, decision_id: uuid.UUID | None = None, limit: int = 100
) -> list[DecisionEvaluation]:
    query = select(DecisionEvaluation).order_by(DecisionEvaluation.created_at.desc()).limit(limit)
    if decision_id:
        query = query.where(DecisionEvaluation.decision_id == decision_id)
    return list(await session.scalars(query))


async def summary(session: AsyncSession, include_synthetic: bool = False, replay: bool = False,
                  reference: bool = False) -> dict[str, list[dict[str, Any]]]:
    """직원·검토자별 집계. 합성(가짜) 데이터로 평가한 것은 기본으로 제외하고, 과거 재생 판단은 실시간 판단과 따로 집계한다.
    재생 판단은 기본으로 모델 학습 종료일 뒤의 것만 센다. reference=True면 결과를 이미 알았을 수 있는 참고용 판단만 센다."""
    query = (
        select(Decision, DecisionEvaluation)
        .join(DecisionEvaluation, DecisionEvaluation.decision_id == Decision.id)
        .where(DecisionEvaluation.status == "evaluated",
               Decision.as_of.is_not(None) if replay else Decision.as_of.is_(None))
    )
    if replay:
        query = query.where(Decision.knowledge != "after_cutoff" if reference else Decision.knowledge == "after_cutoff")
    if not include_synthetic:
        query = query.where(DecisionEvaluation.synthetic.is_(False))
    return summarize(
        Scored(d.employee_id, d.reviewer_id, d.status == "rejected", d.action, e.horizon_days, e.price_return, e.hit,
               d.confidence, e.market_return)
        for d, e in (await session.execute(query)).all()
    )
