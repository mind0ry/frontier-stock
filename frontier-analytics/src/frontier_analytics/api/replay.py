"""replay API: 과거 이벤트 재생·조회와 자체 모의 전략 비교 작업 등록, AI 포함 비교의 계좌·이벤트 준비(core가 호출)."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Request, Response, status
from sqlalchemy.orm import Session

from frontier_analytics.api.schemas import (
    JobOut,
    ReplayDecisionComparisonOut,
    ReplayDecisionComparisonRequest,
    ReplayRequest,
    ReplayRunOut,
    ReplayStrategyComparisonRequest,
)
from frontier_analytics.config import event_thresholds, get_settings
from frontier_analytics.db import get_session
from frontier_analytics.errors import DomainError, to_http
from frontier_analytics.jobs import service as jobs
from frontier_analytics.paper_trading.decision_comparison import prepare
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


@router.post("/strategy-comparisons", response_model=JobOut, status_code=status.HTTP_202_ACCEPTED,
             responses={200: {"model": JobOut, "description": "같은 Idempotency-Key로 이미 등록된 비교 작업"}})
def queue_strategy_comparison(
    body: ReplayStrategyComparisonRequest, request: Request, response: Response, session: SessionDep,
    idempotency_key: Annotated[str | None, Header(max_length=200)] = None,
):
    """모의 계좌로 전략을 비교한다. 반환 ID로 GET /api/v1/jobs/{id}에서 결과를 조회한다."""
    try:
        job, created = jobs.enqueue(session, "replay_strategy_comparison", body.model_dump(mode="json"),
                                    idempotency_key, getattr(request.state, "request_id", None))
    except DomainError as exc:
        raise to_http(exc)
    if not created:
        response.status_code = status.HTTP_200_OK
    return job


@router.post("/decision-comparisons", response_model=ReplayDecisionComparisonOut)
def prepare_decision_comparison(body: ReplayDecisionComparisonRequest, session: SessionDep):
    """지수·정량·AI·정량+AI 계좌와 재생 이벤트를 준비한다. 이벤트는 호출자가 순서대로 처리하며 outbox로 보내지 않는다."""
    settings = get_settings()
    try:
        return prepare(session, body, event_thresholds(settings), allow_synthetic_providers=settings.allow_synthetic_providers)
    except DomainError as exc:
        raise to_http(exc)
