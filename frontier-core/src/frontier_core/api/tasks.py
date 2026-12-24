"""업무·일정 API: 업무 생성(CEO 지시, Idempotency-Key)·목록·조회·취소, 정기 일정 목록·변경(활성화·요일·시각)."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Header, Query, Response, status

from frontier_core.api.deps import RequestIdDep, SessionDep
from frontier_core.errors import DomainError, to_http
from frontier_core.tasks import service
from frontier_core.tasks.schemas import ScheduleOut, ScheduleUpdate, TaskCreate, TaskOrigin, TaskOut, TaskStatus

router = APIRouter(prefix="/api/v1", tags=["tasks"])


@router.post("/tasks", response_model=TaskOut, status_code=status.HTTP_201_CREATED)
async def create_task(
    body: TaskCreate,
    response: Response,
    session: SessionDep,
    request_id: RequestIdDep,
    idempotency_key: Annotated[str | None, Header(max_length=200)] = None,
):
    try:
        task, created = await service.create_task(
            session, body, origin="ceo", idempotency_key=idempotency_key, trace_id=request_id
        )
    except DomainError as exc:
        raise to_http(exc)
    if not created:
        response.status_code = status.HTTP_200_OK
    return task


@router.get("/tasks", response_model=list[TaskOut])
async def list_tasks(
    session: SessionDep,
    status_filter: Annotated[TaskStatus | None, Query(alias="status")] = None,
    employee_id: str | None = None,
    origin: TaskOrigin | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
):
    return await service.list_tasks(session, status_filter, employee_id, limit, origin)


@router.get("/tasks/{task_id}", response_model=TaskOut)
async def get_task(task_id: uuid.UUID, session: SessionDep):
    try:
        return await service.get_task(session, task_id)
    except DomainError as exc:
        raise to_http(exc)


@router.post("/tasks/{task_id}/cancel", response_model=TaskOut)
async def cancel_task(task_id: uuid.UUID, session: SessionDep):
    try:
        return await service.cancel_task(session, task_id)
    except DomainError as exc:
        raise to_http(exc)


@router.get("/schedules", response_model=list[ScheduleOut])
async def list_schedules(session: SessionDep):
    return await service.list_schedules(session)


@router.patch("/schedules/{schedule_id}", response_model=ScheduleOut)
async def update_schedule(schedule_id: str, body: ScheduleUpdate, session: SessionDep):
    try:
        return await service.update_schedule(session, schedule_id, body)
    except DomainError as exc:
        raise to_http(exc)
