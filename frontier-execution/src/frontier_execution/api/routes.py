"""execution API: 계좌, 위험 정책, 주문 의도(접수·조회·취소), 긴급 정지, 감사 기록. 여기서 증권사로 주문을 보내지 않는다."""

import uuid
from functools import lru_cache
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Query, Request, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from frontier_execution.api import schemas as s
from frontier_execution.brokers.base import Broker
from frontier_execution.brokers.sim import SimBroker
from frontier_execution.clients.analytics import AnalyticsMarketData, MarketData
from frontier_execution.config import get_settings
from frontier_execution.db import _session_factory, get_session
from frontier_execution.errors import DomainError, NotFound, to_http
from frontier_execution.orders import reconcile, service
from frontier_execution.storage.models import AuditLog, Fill

router = APIRouter(prefix="/api/v1")
SessionDep = Annotated[Session, Depends(get_session)]


def get_broker() -> Broker:
    return SimBroker(_session_factory(), get_settings())


@lru_cache
def get_market() -> MarketData:
    return AnalyticsMarketData(get_settings())


BrokerDep = Annotated[Broker, Depends(get_broker)]
MarketDep = Annotated[MarketData, Depends(get_market)]


def _detail(session: Session, account) -> s.AccountDetail:
    detail = s.AccountDetail.model_validate(account)
    detail.positions = [s.PositionOut.model_validate(p) for p in service.positions(session, account.id)]
    return detail


@router.post("/accounts", response_model=s.AccountOut, status_code=status.HTTP_201_CREATED, tags=["accounts"])
def create_account(body: s.AccountCreate, session: SessionDep, broker: BrokerDep):
    try:
        return service.create_account(session, body, broker, get_settings())
    except DomainError as exc:
        raise to_http(exc)


@router.get("/accounts", response_model=list[s.AccountDetail], tags=["accounts"])
def list_accounts(session: SessionDep):
    return [_detail(session, account) for account in service.list_accounts(session)]


@router.get("/accounts/{account_id}", response_model=s.AccountDetail, tags=["accounts"])
def get_account(account_id: uuid.UUID, session: SessionDep):
    try:
        return _detail(session, service.get_account(session, account_id))
    except DomainError as exc:
        raise to_http(exc)


@router.post("/accounts/{account_id}/unblock", response_model=s.AccountDetail, tags=["accounts"])
def unblock_account(account_id: uuid.UUID, body: s.ActorReason, session: SessionDep, broker: BrokerDep):
    try:
        return _detail(session, reconcile.unblock(session, broker, account_id, body.actor, body.reason))
    except DomainError as exc:
        raise to_http(exc)


@router.post("/risk-policies", response_model=s.PolicyOut, status_code=status.HTTP_201_CREATED, tags=["risk"])
def create_policy(body: s.PolicyCreate, session: SessionDep):
    return service.create_policy(session, body)


@router.get("/risk-policies/active", response_model=s.PolicyOut, tags=["risk"])
def active_policy(session: SessionDep, currency: s.Currency):
    policy = service.active_policy(session, currency)
    if policy is None:
        raise to_http(NotFound(f"no risk policy for {currency}"))
    return policy


@router.post("/order-intents", response_model=s.IntentOut, status_code=status.HTTP_202_ACCEPTED, tags=["orders"])
def create_intent(
    body: s.IntentCreate, request: Request, response: Response, session: SessionDep, market: MarketDep,
    idempotency_key: Annotated[str, Header(min_length=1, max_length=200)],
):
    """검증을 통과하면 accepted(또는 shadowed), 아니면 rejected와 사유를 돌려준다. 둘 다 202다."""
    try:
        intent, created = service.create_intent(session, body, idempotency_key, market, get_settings(),
                                                trace_id=request.state.request_id[:64])
    except DomainError as exc:
        raise to_http(exc)
    if not created:
        response.status_code = status.HTTP_200_OK
    return intent


@router.get("/order-intents", response_model=list[s.IntentOut], tags=["orders"])
def list_intents(
    session: SessionDep, account_id: uuid.UUID | None = None,
    status: Annotated[str | None, Query(max_length=20)] = None, limit: Annotated[int, Query(ge=1, le=200)] = 50,
):
    return service.list_intents(session, account_id, status, limit)


@router.get("/order-intents/{intent_id}", response_model=s.IntentDetail, tags=["orders"])
def get_intent(intent_id: uuid.UUID, session: SessionDep):
    try:
        detail = s.IntentDetail.model_validate(service.get_intent(session, intent_id))
    except DomainError as exc:
        raise to_http(exc)
    fills = session.scalars(select(Fill).where(Fill.intent_id == intent_id).order_by(Fill.filled_at, Fill.broker_fill_id))
    detail.fills = [s.FillOut.model_validate(f) for f in fills]
    return detail


@router.post("/order-intents/{intent_id}/cancel", response_model=s.IntentOut, tags=["orders"])
def cancel_intent(intent_id: uuid.UUID, body: s.ActorReason, session: SessionDep):
    try:
        return service.request_cancel(session, intent_id, body.actor)
    except DomainError as exc:
        raise to_http(exc)


@router.get("/kill-switch", response_model=s.KillSwitchOut, tags=["risk"])
def get_kill_switch(session: SessionDep):
    return service.kill_switch(session)


@router.put("/kill-switch", response_model=s.KillSwitchOut, tags=["risk"])
def put_kill_switch(body: s.KillSwitchPut, session: SessionDep):
    try:
        return service.set_kill_switch(session, body.engaged, body.actor, body.reason)
    except DomainError as exc:
        raise to_http(exc)


@router.get("/audit", response_model=list[s.AuditOut], tags=["audit"])
def list_audit(session: SessionDep, subject: str | None = None, limit: Annotated[int, Query(ge=1, le=500)] = 100):
    query = select(AuditLog).order_by(AuditLog.id.desc()).limit(limit)
    return session.scalars(query.where(AuditLog.subject == subject) if subject else query).all()
