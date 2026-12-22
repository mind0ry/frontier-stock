"""replay API: 과거 구간 재생 실행(`POST /api/v1/replay/runs`)과 조회(`GET /api/v1/replay/runs/{id}`)."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from frontier_analytics.api.schemas import ReplayRequest, ReplayRunOut
from frontier_analytics.db import get_session
from frontier_analytics.errors import DomainError, to_http
from frontier_analytics.replay import service

router = APIRouter(prefix="/api/v1/replay", tags=["replay"])
SessionDep = Annotated[Session, Depends(get_session)]


@router.post("/runs", response_model=ReplayRunOut, status_code=status.HTTP_201_CREATED)
def start_replay(body: ReplayRequest, session: SessionDep):
    try:
        return service.start_replay(session, body.instrument_ids, body.start, body.end, body.data_source, body.publish)
    except DomainError as exc:
        raise to_http(exc)


@router.get("/runs/{run_id}", response_model=ReplayRunOut)
def get_replay(run_id: uuid.UUID, session: SessionDep):
    try:
        return service.get_run(session, run_id)
    except DomainError as exc:
        raise to_http(exc)
