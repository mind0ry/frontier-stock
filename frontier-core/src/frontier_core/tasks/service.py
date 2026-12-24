"""업무 큐 로직: 업무 생성(중복·멱등·깊이·대기 상한 검사), 조회, 취소, worker용 가져가기(SKIP LOCKED + 임대),
완료·재시도·실패 처리, 정기 일정 실행.

여러 worker가 동시에 돌아도 같은 업무를 두 번 가져가지 않도록 `FOR UPDATE SKIP LOCKED`를 쓴다.
임대가 만료된 running 업무는 다시 가져갈 수 있고, 최대 시도 횟수를 넘으면 실패 처리한다.
"""

import hashlib
import json
import logging
import uuid
from collections.abc import Awaitable, Callable
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from frontier_core.clients.analytics import AnalyticsClientError
from frontier_core.employees.service import get_active_employee, has_permission
from frontier_core.errors import Conflict, DomainError, NotFound
from frontier_core.tasks.models import Schedule, Task
from frontier_core.tasks.rules import (
    CALENDAR_TIMEZONE,
    MAX_QUEUED_PER_EMPLOYEE,
    MAX_TASK_DEPTH,
    next_run_at,
    retry_delay,
)
from frontier_core.tasks.schemas import ScheduleUpdate, TaskCreate

logger = logging.getLogger(__name__)
# (달력, 현지 날짜) → 거래일 여부
SessionCheck = Callable[[str, date], Awaitable[bool]]

# 임대 시간 = 업무 타임아웃 + 여유
LEASE_GRACE_SECONDS = 30


def _now() -> datetime:
    return datetime.now(timezone.utc)


def request_fingerprint(data: TaskCreate) -> str:
    body = data.model_dump(mode="json")
    if body["decision"] is None:
        # 이 필드가 생기기 전에 저장된 요청과 지문이 같도록 뺀다
        del body["decision"]
    payload = json.dumps(body, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(payload.encode()).hexdigest()


async def _by_key(session: AsyncSession, column, value: str | None) -> Task | None:
    if not value:
        return None
    return await session.scalar(select(Task).where(column == value))


async def create_task(
    session: AsyncSession,
    data: TaskCreate,
    origin: str = "ceo",
    origin_ref: str | None = None,
    idempotency_key: str | None = None,
    trace_id: str | None = None,
    commit: bool = True,
    run_mode: str = "normal",
    as_of: datetime | None = None,
    kind: str | None = None,
    params: dict | None = None,
) -> tuple[Task, bool]:
    """반환: (업무, 새로 생성 여부). dedupe_key·idempotency_key가 이미 있으면 기존 업무를 돌려준다.
    kind·params는 시스템이 만드는 업무(복기·교훈 재확인)에만 준다."""
    fingerprint = request_fingerprint(data)
    if (existing := await _by_key(session, Task.idempotency_key, idempotency_key)) is not None:
        if existing.result_meta.get("request_hash") != fingerprint:
            raise Conflict("Idempotency-Key was used with a different request")
        return existing, False
    if (existing := await _by_key(session, Task.dedupe_key, data.dedupe_key)) is not None:
        return existing, False

    employee = await get_active_employee(session, data.employee_id)
    if data.kind == "decision" and not has_permission(employee, "decision:propose"):
        raise Conflict(f"{data.employee_id} cannot propose decisions")
    depth = 0
    if data.parent_id is not None:
        parent = await session.get(Task, data.parent_id)
        if parent is None:
            raise NotFound(f"parent task {data.parent_id} not found")
        depth = parent.depth + 1
        if depth > MAX_TASK_DEPTH:
            raise Conflict(f"task depth {depth} exceeds limit {MAX_TASK_DEPTH}")
    queued = await session.scalar(
        select(func.count()).select_from(Task).where(Task.employee_id == data.employee_id, Task.status == "queued")
    )
    if queued >= MAX_QUEUED_PER_EMPLOYEE:
        raise Conflict(f"employee {data.employee_id} already has {queued} queued tasks")

    task = Task(
        id=uuid.uuid4(),
        employee_id=data.employee_id,
        kind=kind or data.kind,
        params=params or (data.decision.model_dump(mode="json") if data.decision else {}),
        title=data.title,
        instruction=data.instruction,
        priority=data.priority,
        status="queued",
        origin=origin,
        origin_ref=origin_ref,
        parent_id=data.parent_id,
        depth=depth,
        dedupe_key=data.dedupe_key,
        idempotency_key=idempotency_key,
        attempts=0,
        max_attempts=data.max_attempts,
        run_after=_now(),
        timeout_seconds=data.timeout_seconds,
        token_limit=data.token_limit,
        tokens_used=0,
        cancel_requested=False,
        result_meta={"request_hash": fingerprint},
        trace_id=trace_id,
        run_mode=run_mode,
        as_of=as_of,
    )
    session.add(task)
    if not commit:
        await session.flush()
        return task, True
    try:
        await session.commit()
    except IntegrityError:
        # 동시에 같은 키로 생성된 경우 먼저 커밋된 업무를 돌려준다.
        await session.rollback()
        for column, value in ((Task.idempotency_key, idempotency_key), (Task.dedupe_key, data.dedupe_key)):
            if (existing := await _by_key(session, column, value)) is not None:
                return existing, False
        raise
    await session.refresh(task)
    return task, True


async def get_task(session: AsyncSession, task_id: uuid.UUID) -> Task:
    task = await session.get(Task, task_id)
    if task is None:
        raise NotFound(f"task {task_id} not found")
    return task


async def list_tasks(
    session: AsyncSession, status: str | None = None, employee_id: str | None = None, limit: int = 50, origin: str | None = None
) -> list[Task]:
    query = select(Task).order_by(Task.created_at.desc()).limit(limit)
    if status:
        query = query.where(Task.status == status)
    if employee_id:
        query = query.where(Task.employee_id == employee_id)
    if origin:
        query = query.where(Task.origin == origin)
    return list(await session.scalars(query))


async def cancel_task(session: AsyncSession, task_id: uuid.UUID) -> Task:
    """queued는 즉시 취소, running은 취소 요청만 표시(worker가 결과 저장 전에 확인)."""
    task = await session.get(Task, task_id, with_for_update=True)
    if task is None:
        raise NotFound(f"task {task_id} not found")
    if task.status == "queued":
        task.status = "cancelled"
        task.finished_at = _now()
    elif task.status == "running":
        task.cancel_requested = True
    else:
        raise Conflict(f"task is already {task.status}")
    await session.commit()
    await session.refresh(task)
    return task


# ---------- worker 쪽 ----------

_REAP_SQL = text(
    """
    UPDATE tasks
    SET status = CASE WHEN cancel_requested THEN 'cancelled' ELSE 'failed' END,
        error = CASE WHEN cancel_requested THEN error ELSE 'lease expired after max attempts' END,
        lease_owner = NULL, lease_expires_at = NULL, finished_at = clock_timestamp(), updated_at = clock_timestamp()
    WHERE status = 'running' AND lease_expires_at <= clock_timestamp()
      AND (attempts >= max_attempts OR cancel_requested)
    """
)

_CLAIM_SQL = text(
    """
    UPDATE tasks
    SET status = 'running', attempts = attempts + 1, lease_owner = :owner,
        lease_expires_at = clock_timestamp() + make_interval(secs => timeout_seconds + :grace),
        started_at = COALESCE(started_at, clock_timestamp()), updated_at = clock_timestamp()
    WHERE id = (
        SELECT id FROM tasks
        WHERE NOT cancel_requested AND attempts < max_attempts
          AND ((status = 'queued' AND run_after <= clock_timestamp())
               OR (status = 'running' AND lease_expires_at <= clock_timestamp()))
        ORDER BY priority DESC, created_at
        FOR UPDATE SKIP LOCKED
        LIMIT 1
    )
    RETURNING id
    """
)


async def claim_next(session: AsyncSession, worker_id: str) -> Task | None:
    """만료 업무 정리 후 실행할 업무 하나를 임대한다. 없으면 None."""
    await session.execute(_REAP_SQL)
    task_id = (await session.execute(_CLAIM_SQL, {"owner": worker_id, "grace": LEASE_GRACE_SECONDS})).scalar()
    await session.commit()
    if task_id is None:
        return None
    return await session.get(Task, task_id, populate_existing=True)


def _release(task: Task) -> None:
    task.lease_owner = None
    task.lease_expires_at = None


async def _lock_owned_task(session: AsyncSession, task: Task) -> Task | None:
    """같은 worker가 다시 임대했더라도 이전 시도는 현재 업무를 바꿀 수 없다."""
    owner, attempt = task.lease_owner, task.attempts
    current = await session.get(Task, task.id, with_for_update=True, populate_existing=True)
    if (current is not None and current.status == "running" and owner is not None and current.lease_owner == owner
            and current.attempts == attempt and current.lease_expires_at is not None
            and current.lease_expires_at > await session.scalar(select(func.clock_timestamp()))):
        return current
    await session.rollback()
    return None


async def complete_task(
    session: AsyncSession,
    task: Task,
    result: str,
    meta: dict,
    tokens: int,
    on_success: Callable[[Task], Awaitable[None] | None] | None = None,
) -> Task | None:
    """임대가 유효하면 결과를 저장한다. on_success는 같은 트랜잭션에서 호출한다."""
    task = await _lock_owned_task(session, task)
    if task is None:
        return None
    task.tokens_used += tokens
    task.result_meta = {**task.result_meta, **meta}
    _release(task)
    task.finished_at = _now()
    if task.cancel_requested:
        task.status = "cancelled"
    elif task.tokens_used > task.token_limit:
        # 결과는 남기되 한도 초과로 실패 처리한다 (비용 통제).
        task.status = "failed"
        task.result = result
        task.error = f"token limit exceeded: {task.tokens_used} > {task.token_limit}"
    else:
        task.status = "succeeded"
        task.result = result
        task.error = None
        if on_success is not None:
            pending = on_success(task)
            if pending is not None:
                await pending
    await session.commit()
    return task


async def fail_or_retry(session: AsyncSession, task: Task, error: str, final: bool = False, tokens: int = 0,
                        meta: dict | None = None) -> Task | None:
    """final=True면 재시도 없이 바로 실패 처리한다 (재시도해도 소용없는 오류). 답변을 버렸어도 쓴 토큰은 센다."""
    task = await _lock_owned_task(session, task)
    if task is None:
        return None
    _release(task)
    task.error = error
    task.tokens_used += tokens
    task.result_meta = {**task.result_meta, **(meta or {})}
    if task.cancel_requested:
        task.status = "cancelled"
        task.finished_at = _now()
    elif final or task.attempts >= task.max_attempts or task.tokens_used >= task.token_limit:
        task.status = "failed"
        task.finished_at = _now()
    else:
        task.status = "queued"
        task.run_after = _now() + retry_delay(task.attempts)
    await session.commit()
    return task


# ---------- 정기 일정 ----------


async def list_schedules(session: AsyncSession) -> list[Schedule]:
    return list(await session.scalars(select(Schedule).order_by(Schedule.id)))


async def update_schedule(session: AsyncSession, schedule_id: str, data: ScheduleUpdate) -> Schedule:
    schedule = await session.get(Schedule, schedule_id, with_for_update=True)
    if schedule is None:
        raise NotFound(f"schedule {schedule_id} not found")
    if data.weekdays is not None:
        schedule.weekdays = sorted(set(data.weekdays))
    if data.local_time is not None:
        schedule.local_time = data.local_time
    if "calendar" in data.model_fields_set:
        if data.calendar and schedule.timezone != CALENDAR_TIMEZONE[data.calendar]:
            raise DomainError(f"calendar {data.calendar} requires timezone {CALENDAR_TIMEZONE[data.calendar]}")
        schedule.calendar = data.calendar
    if data.enabled is not None:
        schedule.enabled = data.enabled
    schedule.next_run_at = (
        next_run_at(schedule.weekdays, schedule.local_time, schedule.timezone, _now()) if schedule.enabled else None
    )
    await session.commit()
    await session.refresh(schedule)
    return schedule


async def _is_holiday(schedule: Schedule, due: datetime, is_session: SessionCheck | None) -> bool:
    """휴장일이면 True. 확인하지 못하면 업무를 빠뜨리지 않도록 거래일로 본다."""
    if schedule.calendar is None or is_session is None:
        return False
    try:
        return not await is_session(schedule.calendar, due.astimezone(ZoneInfo(schedule.timezone)).date())
    except AnalyticsClientError as exc:
        logger.warning("schedule %s: calendar check failed, running anyway: %s", schedule.id, exc)
        return False


async def run_due_schedules(
    session: AsyncSession, now: datetime | None = None, is_session: SessionCheck | None = None
) -> int:
    """활성 일정 중 시각이 된 것마다 업무를 만든다. 반환: 새로 만든 업무 수. 놓친 회차는 한 번만 실행한다.
    is_session이 있으면 거래소 달력을 지정한 일정은 휴장일 회차를 건너뛴다."""
    now = now or _now()
    schedules = await session.scalars(
        select(Schedule).where(Schedule.enabled.is_(True)).with_for_update(skip_locked=True)
    )
    created_count = 0
    for schedule in schedules:
        if schedule.next_run_at is None:
            schedule.next_run_at = next_run_at(schedule.weekdays, schedule.local_time, schedule.timezone, now)
            continue
        if schedule.next_run_at > now:
            continue
        due = schedule.next_run_at
        if await _is_holiday(schedule, due, is_session):
            logger.info("schedule %s skipped: market holiday", schedule.id)
            schedule.next_run_at = next_run_at(schedule.weekdays, schedule.local_time, schedule.timezone, now)
            continue
        data = TaskCreate(
            employee_id=schedule.employee_id,
            kind=schedule.kind,
            title=schedule.title,
            instruction=schedule.instruction,
            priority=schedule.priority,
            dedupe_key=f"schedule:{schedule.id}:{due.isoformat()}",
        )
        try:
            _, created = await create_task(session, data, origin="schedule", origin_ref=schedule.id, commit=False)
            created_count += int(created)
        except Conflict:
            # 대기 상한 초과 등: 이번 회차는 건너뛴다.
            pass
        schedule.last_run_at = due
        schedule.next_run_at = next_run_at(schedule.weekdays, schedule.local_time, schedule.timezone, now)
    await session.commit()
    return created_count
