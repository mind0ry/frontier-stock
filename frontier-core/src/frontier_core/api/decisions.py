"""투자 판단 API: 제안(`POST /api/v1/decisions`, Idempotency-Key), 목록·조회, 리스크 검토(`/{id}/review`), 모의 주문 실행(`/{id}/execute`)."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Header, Query, Request, Response, status

from frontier_core.api.deps import RequestIdDep, SessionDep, SettingsDep
from frontier_core.decisions import service
from frontier_core.decisions.schemas import DecisionCreate, DecisionOut, DecisionReview
from frontier_core.errors import DomainError, UpstreamError, to_http

router = APIRouter(prefix="/api/v1/decisions", tags=["decisions"])


def _analytics(request: Request):
    return getattr(request.app.state, "analytics_client", None)


@router.post("", response_model=DecisionOut, status_code=status.HTTP_201_CREATED)
async def propose(
    body: DecisionCreate,
    request: Request,
    response: Response,
    session: SessionDep,
    settings: SettingsDep,
    request_id: RequestIdDep,
    idempotency_key: Annotated[str | None, Header(max_length=200)] = None,
):
    try:
        decision, created = await service.propose(
            session, body, _analytics(request), settings.allow_synthetic_market_data, idempotency_key, request_id
        )
    except DomainError as exc:
        raise to_http(exc)
    if not created:
        response.status_code = status.HTTP_200_OK
    return decision


@router.get("", response_model=list[DecisionOut])
async def list_decisions(
    session: SessionDep,
    status_filter: Annotated[str | None, Query(alias="status")] = None,
    instrument_id: str | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
):
    return await service.list_decisions(session, status_filter, instrument_id, limit)


@router.get("/{decision_id}", response_model=DecisionOut)
async def get_decision(decision_id: uuid.UUID, session: SessionDep):
    try:
        return await service.get_decision(session, decision_id)
    except DomainError as exc:
        raise to_http(exc)


@router.post("/{decision_id}/review", response_model=DecisionOut)
async def review(decision_id: uuid.UUID, body: DecisionReview, session: SessionDep):
    try:
        return await service.review(session, decision_id, body)
    except DomainError as exc:
        raise to_http(exc)


@router.post("/{decision_id}/execute", response_model=DecisionOut)
async def execute(decision_id: uuid.UUID, request: Request, session: SessionDep, request_id: RequestIdDep):
    analytics = _analytics(request)
    if analytics is None:
        raise to_http(UpstreamError("analytics client is not configured"))
    try:
        return await service.execute(session, decision_id, analytics, request_id)
    except DomainError as exc:
        raise to_http(exc)
