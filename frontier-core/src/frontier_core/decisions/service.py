"""투자 판단 로직: 제안(권한·멱등·시장 자료 스냅샷) → 독립 리스크 검토(제안자와 다른 risk:review 권한자) → 모의 주문 실행(analytics paper).

MASTER_PROMPT §8: 다수 AI 합의가 독립 검증을 대체하지 않으며, 실제 주문은 execution 서비스에서만 한다. 여기서는 paper만 허용한다.
"""

import hashlib
import json
import uuid
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from frontier_core.clients.analytics import AnalyticsClient, AnalyticsClientError
from frontier_core.decisions.models import Decision
from frontier_core.decisions.schemas import ORDER_ACTIONS, DecisionCreate, DecisionReview
from frontier_core.employees.service import get_active_employee, has_permission
from frontier_core.errors import Conflict, DomainError, NotFound
from frontier_core.policies import service as policies

PROPOSE_PERMISSION = "decision:propose"
REVIEW_PERMISSION = "risk:review"


class Forbidden(DomainError):
    status_code = 403
    code = "forbidden"


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _fingerprint(data: DecisionCreate) -> str:
    return hashlib.sha256(json.dumps(data.model_dump(mode="json"), sort_keys=True).encode()).hexdigest()


async def propose(
    session: AsyncSession,
    data: DecisionCreate,
    analytics: AnalyticsClient | None,
    include_synthetic: bool,
    idempotency_key: str | None = None,
    trace_id: str | None = None,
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

    snapshot: dict = {"status": "disabled"}
    if analytics is not None:
        try:
            snapshot = {"status": "ok", "data": await analytics.market_context(
                data.instrument_id, include_synthetic=include_synthetic, request_id=trace_id
            )}
        except AnalyticsClientError as exc:
            # 시장 자료를 못 받아도 판단 기록은 남기되, 스냅샷 부재를 명시한다.
            snapshot = {"status": "unavailable", "error": str(exc)[:300]}

    decision = Decision(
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
        status="proposed" if data.action in ORDER_ACTIONS else "recorded",
        task_id=data.task_id,
        context_snapshot=snapshot,
        execution={},
        idempotency_key=idempotency_key,
        request_hash=fingerprint,
        trace_id=trace_id,
    )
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


async def review(session: AsyncSession, decision_id: uuid.UUID, data: DecisionReview) -> Decision:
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
    decision.status = "approved" if data.approve else "rejected"
    decision.reviewer_id, decision.review_note, decision.reviewed_at = reviewer.id, data.note, _now()
    await session.commit()
    await session.refresh(decision)
    return decision


async def execute(
    session: AsyncSession, decision_id: uuid.UUID, analytics: AnalyticsClient, trace_id: str | None = None
) -> Decision:
    """승인된 판단을 모의 주문으로 실행한다. 같은 판단은 Idempotency-Key(decision:<id>)로 한 번만 체결된다."""
    decision = await session.get(Decision, decision_id, with_for_update=True)
    if decision is None:
        raise NotFound(f"decision {decision_id} not found")
    if decision.status not in ("approved", "execution_failed"):
        raise Conflict(f"decision is {decision.status}, only approved can be executed")
    if decision.mode != "paper":
        raise Forbidden("only paper mode is allowed")
    side = ORDER_ACTIONS[decision.action]
    # CEO가 활성화한 risk.paper 정책이 있으면 판단 당시 시장 자료의 종가로 주문 금액 한도를 검사한다 (매도는 위험 감소라 검사 제외).
    if side == "buy":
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
    try:
        order = await analytics.place_paper_order(
            decision.paper_account_id, decision.instrument_id, side, decision.quantity,
            idempotency_key=f"decision:{decision.id}", client_ref=f"decision:{decision.id}", request_id=trace_id,
        )
    except AnalyticsClientError as exc:
        decision.status = "execution_failed"
        decision.execution = {"error": str(exc)[:500], "status_code": exc.status_code}
        await session.commit()
        await session.refresh(decision)
        return decision
    decision.execution = {
        "paper_order_id": order.get("id"),
        "order_status": order.get("status"),
        "fill_price": order.get("fill_price"),
        "reject_reason": order.get("reject_reason"),
        "price_date": order.get("price_date"),
    }
    decision.status = "executed" if order.get("status") == "filled" else "execution_failed"
    decision.executed_at = _now()
    await session.commit()
    await session.refresh(decision)
    return decision
