"""조건별 모의 매매 연구 결과 조회 API: 목록과 단건. 실행은 `POST /api/v1/jobs`의 kind=pattern_study,
이슈별 대응표는 kind=issue_playbook."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from frontier_analytics.api.schemas import IssuePlaybookOut, PatternStudyOut, PatternStudySummary
from frontier_analytics.db import get_session
from frontier_analytics.errors import DomainError, to_http
from frontier_analytics.pattern_research import service
from frontier_analytics.pattern_research.issues import IssuePlaybook

router = APIRouter(prefix="/api/v1/pattern-studies", tags=["pattern-studies"])
issue_router = APIRouter(prefix="/api/v1/issue-playbooks", tags=["pattern-studies"])
SessionDep = Annotated[Session, Depends(get_session)]


@router.get("", response_model=list[PatternStudySummary])
def list_studies(session: SessionDep, limit: Annotated[int, Query(ge=1, le=100)] = 20):
    return service.list_studies(session, limit)


@issue_router.get("", response_model=list[IssuePlaybookOut])
def list_playbooks(session: SessionDep, limit: Annotated[int, Query(ge=1, le=20)] = 1):
    """이슈별 대응표 (최근부터). 이슈 매매는 가장 최근 것을 쓴다."""
    return session.scalars(select(IssuePlaybook).order_by(IssuePlaybook.created_at.desc()).limit(limit)).all()


@router.get("/{study_id}", response_model=PatternStudyOut)
def get_study(study_id: uuid.UUID, session: SessionDep):
    try:
        study = service.get_study(session, study_id)
    except DomainError as exc:
        raise to_http(exc)
    labels = {r["signal"]: service.signal_label(r["signal"]) for r in study.results}
    return PatternStudyOut.model_validate(study).model_copy(update={"labels": labels})
