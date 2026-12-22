"""백테스트·모의투자 API: `POST/GET /api/v1/backtests`, `POST/GET /api/v1/paper/accounts`, `POST /api/v1/paper/orders`(Idempotency-Key), 계좌별 주문 목록."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Query, Response, status
from sqlalchemy.orm import Session

from frontier_analytics.api.schemas import (
    BacktestOut,
    BacktestRequest,
    PaperAccountCreate,
    PaperAccountOut,
    PaperOrderCreate,
    PaperOrderOut,
    PaperPositionOut,
)
from frontier_analytics.backtest import service as backtests
from frontier_analytics.backtest.engine import CostModel
from frontier_analytics.db import get_session
from frontier_analytics.errors import DomainError, to_http
from frontier_analytics.paper_trading import service as paper
from frontier_analytics.paper_trading.models import PaperAccount
from frontier_analytics.providers.registry import SYNTHETIC_SOURCES

router = APIRouter(prefix="/api/v1", tags=["research"])
SessionDep = Annotated[Session, Depends(get_session)]
# 모의투자 기본 비용 가정 (백테스트 기본값과 동일)
PAPER_COSTS = CostModel()


@router.post("/backtests", response_model=BacktestOut, status_code=status.HTTP_201_CREATED)
def create_backtest(body: BacktestRequest, session: SessionDep):
    """동기 실행 후 결과를 반환한다 (향후 장기 작업은 202 + 조회 방식으로 전환)."""
    costs = CostModel(**body.costs.model_dump())
    try:
        return backtests.run_and_store(
            session, body.instrument_id, body.strategy, body.params, body.start, body.end, body.data_source,
            body.initial_cash, costs, SYNTHETIC_SOURCES,
        )
    except DomainError as exc:
        raise to_http(exc)


@router.get("/backtests/{run_id}", response_model=BacktestOut)
def get_backtest(run_id: uuid.UUID, session: SessionDep):
    try:
        return backtests.get_run(session, run_id)
    except DomainError as exc:
        raise to_http(exc)


def _account_out(session: Session, account: PaperAccount) -> PaperAccountOut:
    value = paper.valuation(session, account, SYNTHETIC_SOURCES)
    return PaperAccountOut(
        id=account.id, name=account.name, currency=account.currency, initial_cash=account.initial_cash,
        cash=account.cash, allow_synthetic=account.allow_synthetic, purpose=account.purpose,
        market_value=value["market_value"], equity=value["equity"], return_=value["return"],
        positions=[PaperPositionOut(**p) for p in value["positions"]], created_at=account.created_at,
    )


@router.post("/paper/accounts", response_model=PaperAccountOut, status_code=status.HTTP_201_CREATED,
             response_model_by_alias=True)
def create_account(body: PaperAccountCreate, session: SessionDep):
    try:
        account = paper.create_account(
            session, body.name, body.currency, body.initial_cash, body.allow_synthetic, body.purpose
        )
    except DomainError as exc:
        raise to_http(exc)
    return _account_out(session, account)


@router.get("/paper/accounts/{account_id}", response_model=PaperAccountOut, response_model_by_alias=True)
def get_account(account_id: uuid.UUID, session: SessionDep):
    try:
        return _account_out(session, paper.get_account(session, account_id))
    except DomainError as exc:
        raise to_http(exc)


@router.get("/paper/accounts/{account_id}/orders", response_model=list[PaperOrderOut])
def list_orders(account_id: uuid.UUID, session: SessionDep, limit: Annotated[int, Query(ge=1, le=500)] = 100):
    try:
        return paper.list_orders(session, account_id, limit)
    except DomainError as exc:
        raise to_http(exc)


@router.post("/paper/orders", response_model=PaperOrderOut, status_code=status.HTTP_201_CREATED)
def place_order(
    body: PaperOrderCreate,
    response: Response,
    session: SessionDep,
    idempotency_key: Annotated[str | None, Header(max_length=200)] = None,
):
    """가상 주문 (실제 주문 아님). 거절도 201로 기록을 돌려주며 status=rejected와 사유를 담는다."""
    req = paper.OrderRequest(body.account_id, body.instrument_id, body.side, body.quantity, body.client_ref)
    try:
        order, created = paper.place_order(session, req, PAPER_COSTS, SYNTHETIC_SOURCES, idempotency_key)
    except DomainError as exc:
        raise to_http(exc)
    if not created:
        response.status_code = status.HTTP_200_OK
    return order
