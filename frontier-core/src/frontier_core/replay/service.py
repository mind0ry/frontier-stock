"""재생 비교 진행: worker가 부를 때마다 한 단계씩 나아간다. 단계마다 저장하므로 중간에 끊겨도 이어서 진행한다.

준비: analytics에 계좌와 이벤트를 만들고 AI·정량+AI 계좌를 이 실행에만 연결한다.
진행: 가상 시각 순서로 이벤트를 하나 넣고, 그 분석과 두 계좌의 판단·주문이 끝나야 다음 이벤트를 넣는다.
  한꺼번에 넣으면 직원별 대기 상한을 넘은 이벤트가 버려지고, 앞선 판단보다 계좌의 시계가 먼저 갈 수 있다.
마무리: 모든 계좌의 시계를 종료 시각까지 나눠 옮기고 성과를 비교한다.
"""

import logging
import uuid
from datetime import date, datetime, timedelta, timezone
from typing import Any

from sqlalchemy import func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from frontier_core.clients.analytics import AnalyticsClient, AnalyticsClientError
from frontier_core.decisions import service as decisions
from frontier_core.decisions.models import Decision, DecisionRoute
from frontier_core.decisions.routes import undecided
from frontier_core.employees.service import get_active_employee, has_permission
from frontier_core.errors import Conflict, DomainError, NotFound, UpstreamError
from frontier_core.evaluation.usage import by_account
from frontier_core.events.models import InboundEvent
from frontier_core.events.schemas import MarketEventIn
from frontier_core.events.service import receive_event
from frontier_core.replay.models import ACTIVE, ReplayComparison
from frontier_core.replay.schemas import ReplayComparisonCreate
from frontier_core.tasks.models import Task

logger = logging.getLogger(__name__)
# AI가 판단하는 계좌
AI_ROLES = ("ai", "quant_ai")
# 마무리에서 한 번에 옮길 기간. 다른 업무가 오래 기다리지 않게 나눈다
ADVANCE_STEP = timedelta(days=60)


def _now() -> datetime:
    return datetime.now(timezone.utc)


async def create(session: AsyncSession, data: ReplayComparisonCreate, allow_synthetic: bool,
                 idempotency_key: str | None = None) -> tuple[ReplayComparison, bool]:
    request = data.model_dump(mode="json")

    async def existing() -> ReplayComparison | None:
        found = await session.scalar(select(ReplayComparison).where(ReplayComparison.idempotency_key == idempotency_key)
                                     ) if idempotency_key else None
        if found is not None and found.request != request:
            raise Conflict("Idempotency-Key was used with a different request")
        return found

    if (found := await existing()) is not None:
        return found, False
    if data.allow_synthetic and not allow_synthetic:
        raise DomainError("synthetic market data is disabled")
    employee = await get_active_employee(session, data.employee_id)
    if not has_permission(employee, decisions.PROPOSE_PERMISSION):
        raise decisions.Forbidden(f"{data.employee_id} lacks {decisions.PROPOSE_PERMISSION}")
    run = ReplayComparison(id=uuid.uuid4(), request=request, status="preparing", accounts={}, events=[], next_event=0, warnings=[],
                           idempotency_key=idempotency_key)
    session.add(run)
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        if (found := await existing()) is None:
            raise
        return found, False
    await session.refresh(run)
    return run, True


async def get(session: AsyncSession, run_id: uuid.UUID) -> ReplayComparison:
    run = await session.get(ReplayComparison, run_id)
    if run is None:
        raise NotFound(f"replay comparison {run_id} not found")
    return run


async def list_runs(session: AsyncSession, limit: int) -> list[ReplayComparison]:
    return list(await session.scalars(select(ReplayComparison).order_by(ReplayComparison.created_at.desc()).limit(limit)))


def _run_tasks(run: ReplayComparison):
    """이 실행의 분석과 판단 업무 조건."""
    events = select(InboundEvent.task_id).where(InboundEvent.payload["replay_run_id"].astext == str(run.id))
    accounts = [run.accounts[role] for role in AI_ROLES if run.accounts.get(role)]
    return or_(Task.id.in_(events), (Task.kind == "decision") & Task.params["paper_account_id"].astext.in_(accounts))


async def _close(session: AsyncSession, run: ReplayComparison, status: str, error: str | None = None) -> None:
    """끝난 실행의 연결을 끄고 남은 업무를 취소한다. 커밋은 호출자."""
    run.status, run.error, run.finished_at = status, error, _now()
    await session.execute(update(DecisionRoute).where(DecisionRoute.replay_run_id == run.id).values(enabled=False))
    await session.execute(update(Task).where(_run_tasks(run), Task.status == "queued").values(status="cancelled", finished_at=_now())
                          .execution_options(synchronize_session=False))
    await session.execute(update(Task).where(_run_tasks(run), Task.status == "running").values(cancel_requested=True)
                          .execution_options(synchronize_session=False))


async def cancel(session: AsyncSession, run_id: uuid.UUID) -> ReplayComparison:
    run = await session.get(ReplayComparison, run_id, with_for_update=True)
    if run is None:
        raise NotFound(f"replay comparison {run_id} not found")
    if run.status not in ACTIVE:
        raise Conflict(f"replay comparison is already {run.status}")
    await _close(session, run, "cancelled")
    await session.commit()
    await session.refresh(run)
    return run


async def advance_comparisons(session: AsyncSession, analytics: AnalyticsClient) -> bool:
    """가장 먼저 등록한 비교를 한 단계 진행한다. 반환: 바로 이어서 할 일이 있으면 True."""
    run_id = await session.scalar(select(ReplayComparison.id).where(ReplayComparison.status.in_(ACTIVE))
                                  .order_by(ReplayComparison.created_at, ReplayComparison.id).limit(1))
    if run_id is None:
        return False
    run = await _lock(session, run_id)
    if run is None:
        await session.rollback()
        return False
    try:
        return await {"preparing": _prepare, "running": _feed, "finishing": _finish}[run.status](session, run, analytics)
    except AnalyticsClientError as exc:
        await session.rollback()
        if exc.status_code is None or exc.status_code >= 500:
            logger.warning("replay comparison %s waits: %s", run_id, exc)
            return False
        error = str(exc)[:1000]
    except (Conflict, UpstreamError) as exc:
        # 다른 업무로 대기열이 찼거나 주문 결과를 확인하지 못했다. 다음에 다시 시도한다
        await session.rollback()
        logger.warning("replay comparison %s waits: %s", run_id, exc.message)
        return False
    # 요청 자체가 거절됐으면 다시 해도 같다
    if (run := await _lock(session, run_id)) is not None:
        await _close(session, run, "failed", error)
    await session.commit()
    return True


async def _lock(session: AsyncSession, run_id: uuid.UUID) -> ReplayComparison | None:
    return await session.scalar(select(ReplayComparison).where(ReplayComparison.id == run_id, ReplayComparison.status.in_(ACTIVE))
                                .with_for_update(skip_locked=True).execution_options(populate_existing=True))


async def _prepare(session: AsyncSession, run: ReplayComparison, analytics: AnalyticsClient) -> bool:
    body = {k: v for k, v in run.request.items() if k != "employee_id"}
    prepared = await analytics.prepare_comparison({**body, "comparison_id": str(run.id)}, str(run.id))
    run.accounts, run.events, run.warnings = prepared["accounts"], prepared["events"], prepared["warnings"]
    run.start_at, run.end_at = (datetime.fromisoformat(prepared[key]) for key in ("start_at", "end_at"))
    for role in AI_ROLES:
        session.add(DecisionRoute(
            paper_account_id=run.accounts[role], employee_id=run.request["employee_id"], currency=run.request["currency"],
            run_mode="replay", auto_execute=True, enabled=True, active_since=run.created_at, replay_run_id=run.id,
            signal_account_id=run.accounts["quant"] if role == "quant_ai" else None))
    run.status = "running"
    await session.commit()
    return True


async def _settle_orders(session: AsyncSession, accounts: list[str], analytics: AnalyticsClient, statuses: tuple[str, ...]) -> None:
    """판단은 저장됐지만 주문 결과를 확인하지 못한 것을 같은 키로 다시 보낸다. 여전히 모르면 UpstreamError."""
    rows = (await session.execute(select(Decision.id, Decision.status, Decision.execution).where(
        Decision.paper_account_id.in_(accounts), Decision.status.in_(statuses)).order_by(Decision.as_of))).all()
    for decision_id, status, execution in rows:
        if status == "execution_failed" and not _unknown(execution):
            continue
        decision = await decisions.execute(session, decision_id, analytics)
        if decision.status == "execution_failed" and _unknown(decision.execution):
            raise UpstreamError(f"order for decision {decision_id} is not confirmed")


def _unknown(execution: dict[str, Any]) -> bool:
    """연결이 끊겨 주문이 접수됐는지 모르는 실패인지. 정책 위반이나 거절은 확정된 결과다."""
    code = execution.get("status_code")
    return "status_code" in execution and (code is None or code >= 500)


async def _feed(session: AsyncSession, run: ReplayComparison, analytics: AnalyticsClient) -> bool:
    run_id, accounts = run.id, [run.accounts[role] for role in AI_ROLES]
    if await session.scalar(select(func.count()).select_from(Task).where(_run_tasks(run), Task.status.in_(("queued", "running")))):
        await session.rollback()
        return False
    for route in (await session.scalars(select(DecisionRoute).where(DecisionRoute.replay_run_id == run_id))).all():
        if (await session.execute(undecided(route).limit(1))).first() is not None:
            # 판단 업무를 아직 만들지 못했다 (plan_decisions가 다음 차례에 만든다)
            await session.rollback()
            return False
    # 주문이 빠진 채 시계가 지나가면 그 주문은 다시 낼 수 없다. 확인 과정에서 커밋하므로 다시 잠근다
    await _settle_orders(session, accounts, analytics, ("approved", "execution_failed"))
    run = await _lock(session, run_id)
    if run is None or run.status != "running":
        await session.rollback()
        return False
    if run.next_event >= len(run.events):
        run.status = "finishing"
        await session.commit()
        return True
    event = MarketEventIn.model_validate(run.events[run.next_event])
    run.next_event += 1
    # 이벤트 기록·분석 업무·진행 위치를 함께 저장한다
    _, duplicate = await receive_event(session, event, process_synthetic=True, price_source=run.request["data_source"])
    if duplicate:
        await session.commit()
    return True


async def _finish(session: AsyncSession, run: ReplayComparison, analytics: AnalyticsClient) -> bool:
    accounts = [account for account in run.accounts.values() if account]
    for account_id in accounts:
        clock = datetime.fromisoformat((await analytics.paper_account(account_id, str(run.id)))["replay_clock"])
        if clock < run.end_at:
            await analytics.advance_replay(account_id, min(clock + ADVANCE_STEP, run.end_at).isoformat(), str(run.id))
            await session.rollback()
            return True
    run_id, ai_accounts = run.id, [run.accounts[role] for role in AI_ROLES]
    await _settle_orders(session, ai_accounts, analytics, ("submitted",))
    run = await _lock(session, run_id)
    if run is None:
        await session.rollback()
        return False
    report = await analytics.get("/api/v1/paper/comparison", str(run_id), {
        "currency": run.request["currency"], "account_id": accounts, "replay": "true",
        "include_synthetic": str(run.request["allow_synthetic"]).lower()})
    if report["accounts"]:
        usage = await by_account(session, accounts, date.fromisoformat(report["start"]), date.fromisoformat(report["end"]))
        report["accounts"] = [{**a, "ai_usage": usage[a["account_id"]]} for a in report["accounts"]]
    failed = dict((await session.execute(select(Task.kind, func.count()).where(
        _run_tasks(run), Task.status.in_(("failed", "cancelled"))).group_by(Task.kind))).tuples().all())
    orders = await session.scalar(select(func.count()).select_from(Decision).where(
        Decision.paper_account_id.in_(ai_accounts), Decision.status == "execution_failed"))
    failures = {"analysis": failed.get("analysis", 0), "decision": failed.get("decision", 0), "order": orders}
    if any(failures.values()):
        run.warnings = [*run.warnings, {"code": "incomplete_decisions",
                                        "message": "일부 분석·판단·주문이 실패해 AI 계좌 성과가 온전하지 않다"}]
    run.result = {"comparison": report, "failures": failures}
    await _close(session, run, "succeeded")
    await session.commit()
    return True
