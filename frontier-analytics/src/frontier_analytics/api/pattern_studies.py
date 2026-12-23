"""조건별 모의 매매 연구 결과 조회 API: 목록과 단건. 실행은 `POST /api/v1/jobs`의 kind=pattern_study."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from frontier_analytics.api.schemas import PatternStudyOut, PatternStudySummary
from frontier_analytics.db import get_session
from frontier_analytics.errors import DomainError, to_http
from frontier_analytics.pattern_research import service

router = APIRouter(prefix="/api/v1/pattern-studies", tags=["pattern-studies"])
SessionDep = Annotated[Session, Depends(get_session)]


@router.get("", response_model=list[PatternStudySummary])
def list_studies(session: SessionDep, limit: Annotated[int, Query(ge=1, le=100)] = 20):
    return service.list_studies(session, limit)


@router.get("/{study_id}", response_model=PatternStudyOut)
def get_study(study_id: uuid.UUID, session: SessionDep):
    try:
        return service.get_study(session, study_id)
    except DomainError as exc:
        raise to_http(exc)
