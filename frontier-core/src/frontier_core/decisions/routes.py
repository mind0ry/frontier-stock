"""판단 계좌 연결: 시장 이벤트 분석이 끝나면 어느 모의 계좌의 투자 판단으로 이어 갈지 정하고, 판단 업무를 만든다.

재생 비교(replay/service.py)가 만든 연결은 그 재생 실행의 분석만 보고, 다른 연결은 재생 비교의 분석을 보지 않는다.
연결이 없으면 아무 판단도 만들지 않는다(기본). 연결 하나마다 분석 1건에 AI 호출이 1번 더 든다.
과거 재생은 가상 시각 순서로 하나씩 처리한다: 앞선 분석과 판단이 끝나야 다음 판단 업무를 만든다.
"""

from datetime import datetime, timedelta, timezone

from sqlalchemy import String, cast, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from frontier_core.clients.analytics import AnalyticsClient, AnalyticsClientError
from frontier_core.decisions.models import DecisionRoute
from frontier_core.decisions.service import PROPOSE_PERMISSION, Forbidden
from frontier_core.employees.service import get_active_employee, has_permission
from frontier_core.errors import Conflict, DomainError, NotFound, UpstreamError
from frontier_core.events.models import InboundEvent
from frontier_core.replay.models import ReplayComparison
from frontier_core.tasks.models import Task
from frontier_core.tasks.schemas import DecisionTarget, TaskCreate
from frontier_core.tasks.service import create_task

CURRENCY = {"XKRX": "KRW", "XKOS": "KRW", "XNAS": "USD", "XNYS": "USD", "XASE": "USD", "ARCX": "USD"}
# 실시간 분석은 이 시간이 지나면 판단하지 않는다 (오래된 분석으로 주문하지 않음)
MAX_ANALYSIS_AGE = timedelta(hours=24)
# 다른 업무가 밀리지 않게 한 직원에게 한 번에 쌓아 두는 판단 업무 수
MAX_WAITING = 10
ACTIVE = ("queued", "running")


async def set_route(
    session: AsyncSession, account_id: str, employee_id: str, enabled: bool, auto_execute: bool,
    analytics: AnalyticsClient | None, trace_id: str | None,
) -> DecisionRoute:
    employee = await get_active_employee(session, employee_id)
    if not has_permission(employee, PROPOSE_PERMISSION):
        raise Forbidden(f"{employee_id} lacks {PROPOSE_PERMISSION}")
    if analytics is None:
        raise UpstreamError("analytics client is not configured")
    try:
        account = await analytics.paper_account(account_id, trace_id)
    except AnalyticsClientError as exc:
        raise (NotFound("paper account not found") if exc.status_code == 404 else UpstreamError(str(exc))) from exc
    run_mode = "replay" if account["replay_clock"] else "normal"
    if auto_execute and run_mode != "replay":
        raise DomainError("auto_execute is only for replay accounts; normal decisions need an independent review")
    if account["strategy"]:
        raise Conflict("strategy accounts are driven by their strategy, not by AI decisions")
    route = await session.get(DecisionRoute, account_id, with_for_update=True)
    if route is None:
        route = DecisionRoute(paper_account_id=account_id, enabled=False)
        session.add(route)
    elif route.replay_run_id is not None:
        raise Conflict("this account is managed by a replay comparison")
    if enabled and not route.enabled:
        # 연결하기 전에 끝난 분석까지 거슬러 판단하지 않는다
        route.active_since = datetime.now(timezone.utc)
    route.employee_id, route.currency, route.run_mode = employee_id, account["currency"], run_mode
    route.enabled, route.auto_execute = enabled, auto_execute
    await session.commit()
    await session.refresh(route)
    return route


async def list_routes(session: AsyncSession) -> list[DecisionRoute]:
    return list(await session.scalars(select(DecisionRoute).order_by(DecisionRoute.active_since)))


def _in_scope(route: DecisionRoute):
    run_id = InboundEvent.payload["replay_run_id"].astext
    if route.replay_run_id is not None:
        return run_id == str(route.replay_run_id)
    return ~select(ReplayComparison.id).where(cast(ReplayComparison.id, String) == run_id).exists()


def undecided(route: DecisionRoute):
    """연결된 계좌의 판단으로 아직 이어지지 않은 성공한 분석과 그 이벤트를 찾는 조회."""
    done = aliased(Task)
    exchanges = [k for k, v in CURRENCY.items() if v == route.currency]
    return (
        select(Task, InboundEvent)
        .join(InboundEvent, InboundEvent.task_id == Task.id)
        .where(Task.origin == "event", Task.kind == "analysis", Task.status == "succeeded", Task.run_mode == route.run_mode,
               Task.finished_at >= route.active_since, _in_scope(route),
               func.split_part(InboundEvent.instrument_id, ":", 1).in_(exchanges),
               ~select(done.id).where(
                   done.dedupe_key == func.concat("decision:", Task.id, ":", route.paper_account_id)).exists()))


async def plan_decisions(session: AsyncSession) -> int:
    """끝난 이벤트 분석 중 아직 판단으로 이어지지 않은 것의 판단 업무를 만든다. 반환: 만든 수."""
    created = 0
    # 중간에 롤백해도 다음 연결을 볼 수 있게 ID로 다시 읽는다
    for account_id in (await session.scalars(select(DecisionRoute.paper_account_id).where(DecisionRoute.enabled))).all():
        route = await session.get(DecisionRoute, account_id)
        active = await session.scalar(select(func.count()).select_from(Task).where(
            Task.kind == "decision", Task.status.in_(ACTIVE),
            Task.params["paper_account_id"].astext == route.paper_account_id))
        room = (1 if route.run_mode == "replay" else MAX_WAITING) - active
        if room <= 0:
            continue
        query = undecided(route).order_by(func.coalesce(Task.as_of, Task.finished_at), Task.created_at).limit(room)
        if route.run_mode == "normal":
            query = query.where(Task.finished_at >= datetime.now(timezone.utc) - MAX_ANALYSIS_AGE)
        for analysis, event in (await session.execute(query)).all():
            if analysis.as_of is not None and await session.scalar(select(func.count()).select_from(Task).join(
                    InboundEvent, InboundEvent.task_id == Task.id).where(
                    _in_scope(route), Task.origin == "event", Task.run_mode == "replay", Task.status.in_(ACTIVE),
                    Task.as_of <= analysis.as_of)):
                break
            target = DecisionTarget(instrument_id=event.instrument_id, paper_account_id=route.paper_account_id)
            params = target.model_dump(mode="json")
            if route.replay_run_id is not None:
                params["data_source"] = analysis.params["data_source"]
                if route.signal_account_id:
                    params["signal_account_id"] = route.signal_account_id
            try:
                await create_task(
                    session, TaskCreate(
                        employee_id=route.employee_id, kind="decision", title=f"[투자 판단] {event.instrument_id}",
                        instruction=(f"{event.instrument_id}에 대한 동료의 이벤트 분석과 참고 자료를 독립적으로 검토하고, "
                                     "이 모의 계좌에서 지금 할 행동을 하나 정하라."),
                        priority=6, parent_id=analysis.id,
                        dedupe_key=f"decision:{analysis.id}:{route.paper_account_id}",
                        decision=target),
                    origin="employee", origin_ref=f"task:{analysis.id}", trace_id=analysis.trace_id,
                    run_mode=analysis.run_mode, as_of=analysis.as_of, params=params)
                created += 1
            except Conflict:
                # 대기 상한 초과·직원 비활성: 다음 확인 때 다시 시도한다
                await session.rollback()
                break
    return created
