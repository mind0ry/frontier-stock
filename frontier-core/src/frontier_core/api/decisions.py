"""투자 판단 API: 제안(`POST /api/v1/decisions`, Idempotency-Key), 목록·조회, 리스크 검토(`/{id}/review`), 모의 주문 실행(`/{id}/execute`),
판단 계좌 연결(`/routes`)."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Header, Query, Request, Response, status

from frontier_core.api.deps import RequestIdDep, SessionDep, SettingsDep
from frontier_core.decisions import routes, service
from frontier_core.decisions.schemas import DecisionCreate, DecisionOut, DecisionReview, RouteIn, RouteOut
from frontier_core.errors import DomainError, to_http

router = APIRouter(prefix="/api/v1/decisions", tags=["decisions"])


def _analytics(request: Request):
    return getattr(request.app.state, "analytics_client", None)


def _execution(request: Request):
    return getattr(request.app.state, "execution_client", None)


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
            session, body, _analytics(request), settings.allow_synthetic_market_data, idempotency_key, request_id,
            settings.ai_model_cutoffs,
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


@router.get("/routes", response_model=list[RouteOut])
async def list_routes(session: SessionDep):
    """이벤트 분석을 투자 판단으로 이어 갈 모의 계좌 목록."""
    return await routes.list_routes(session)


@router.put("/routes/{account_id}", response_model=RouteOut)
async def set_route(account_id: uuid.UUID, body: RouteIn, request: Request, session: SessionDep, request_id: RequestIdDep):
    try:
        return await routes.set_route(session, str(account_id), body.employee_id, body.enabled, body.auto_execute,
                                      _analytics(request), request_id)
    except DomainError as exc:
        raise to_http(exc)


@router.get("/{decision_id}", response_model=DecisionOut)
async def get_decision(decision_id: uuid.UUID, session: SessionDep):
    try:
        return await service.get_decision(session, decision_id)
    except DomainError as exc:
        raise to_http(exc)


@router.post("/{decision_id}/review", response_model=DecisionOut)
async def review(
    decision_id: uuid.UUID, body: DecisionReview, request: Request, session: SessionDep, request_id: RequestIdDep
):
    try:
        return await service.review(session, decision_id, body, _execution(request), request_id)
    except DomainError as exc:
        raise to_http(exc)


@router.post("/{decision_id}/execute", response_model=DecisionOut)
async def execute(decision_id: uuid.UUID, request: Request, session: SessionDep, request_id: RequestIdDep):
    try:
        return await service.execute(session, decision_id, _analytics(request), _execution(request), request_id)
    except DomainError as exc:
        raise to_http(exc)
