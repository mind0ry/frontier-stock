"""정기 작업 일정 API: 목록(`GET /api/v1/job-schedules`), 등록·수정(`PUT /{id}`, enabled=false로 중지)."""

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Response, status
from pydantic import ValidationError
from sqlalchemy.orm import Session

from frontier_analytics.api.jobs import params_error
from frontier_analytics.api.schemas import JobScheduleOut, JobSchedulePut
from frontier_analytics.db import get_session
from frontier_analytics.jobs import schedules

router = APIRouter(prefix="/api/v1/job-schedules", tags=["jobs"])
SessionDep = Annotated[Session, Depends(get_session)]


@router.get("", response_model=list[JobScheduleOut])
def list_schedules(session: SessionDep):
    return schedules.list_schedules(session)


@router.put("/{schedule_id}", response_model=JobScheduleOut)
def put_schedule(
    schedule_id: Annotated[str, Path(max_length=50, pattern=r"^[a-z0-9][a-z0-9_-]*$")],
    body: JobSchedulePut,
    response: Response,
    session: SessionDep,
):
    try:
        schedule, created = schedules.upsert_schedule(
            session, schedule_id, body.kind, body.params, body.weekdays, body.local_time, body.timezone, body.enabled,
            calendar=body.calendar, repeat_minutes=body.repeat_minutes, until_time=body.until_time,
        )
    except ValidationError as exc:
        raise params_error(exc)
    if created:
        response.status_code = status.HTTP_201_CREATED
    return schedule
