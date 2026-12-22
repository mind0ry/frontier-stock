"""장기 작업 API: 등록(`POST /api/v1/jobs`, 202 + job id, Idempotency-Key), 목록, 단건 조회, 대기 작업 취소."""

import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, Query, Request, Response, status
from fastapi.exceptions import RequestValidationError
from pydantic import ValidationError
from sqlalchemy.orm import Session

from frontier_analytics.api.schemas import JobCreate, JobKindName, JobOut
from frontier_analytics.db import get_session
from frontier_analytics.errors import DomainError, to_http
from frontier_analytics.jobs import service

router = APIRouter(prefix="/api/v1/jobs", tags=["jobs"])
SessionDep = Annotated[Session, Depends(get_session)]


def params_error(exc: ValidationError) -> RequestValidationError:
    """작업 params 검증 오류를 동기 API와 같은 422 형식으로 바꾼다 (오류 위치만 body.params 아래로 옮긴다)."""
    return RequestValidationError([
        {**e, "loc": ("body", "params", *e["loc"])} for e in exc.errors(include_url=False, include_context=False)
    ])


@router.post("", response_model=JobOut, status_code=status.HTTP_202_ACCEPTED)
def create_job(
    body: JobCreate,
    request: Request,
    response: Response,
    session: SessionDep,
    idempotency_key: Annotated[str | None, Header(max_length=200)] = None,
):
    """params 형식은 kind에 해당하는 동기 API의 요청 본문과 같다 (run_strategy는 {"account_id"}, daily_pipeline은 DailyPipelineRequest)."""
    try:
        job, created = service.enqueue(
            session, body.kind, body.params, idempotency_key, getattr(request.state, "request_id", None)
        )
    except ValidationError as exc:
        raise params_error(exc)
    except DomainError as exc:
        raise to_http(exc)
    if not created:
        response.status_code = status.HTTP_200_OK
    return job


@router.get("", response_model=list[JobOut])
def list_jobs(
    session: SessionDep,
    status_filter: Annotated[
        Literal["queued", "running", "succeeded", "failed", "cancelled"] | None, Query(alias="status")
    ] = None,
    kind: JobKindName | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
):
    return service.list_jobs(session, status_filter, kind, limit)


@router.get("/{job_id}", response_model=JobOut)
def get_job(job_id: uuid.UUID, session: SessionDep):
    try:
        return service.get_job(session, job_id)
    except DomainError as exc:
        raise to_http(exc)


@router.post("/{job_id}/cancel", response_model=JobOut)
def cancel_job(job_id: uuid.UUID, session: SessionDep):
    try:
        return service.cancel(session, job_id)
    except DomainError as exc:
        raise to_http(exc)
