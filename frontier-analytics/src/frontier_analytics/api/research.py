"""백테스트·모의투자 API: `POST/GET /api/v1/backtests`, `POST /api/v1/backtests/walk-forward`,
`POST /api/v1/backtests/portfolio`, 계좌 목록·비교, 전략 실행(`/paper/accounts/{id}/run-strategy`),
`POST/GET /api/v1/paper/accounts`, `POST /api/v1/paper/orders`(Idempotency-Key), 계좌별 주문 목록,
비교 그룹 평가(`/paper/comparison`), 전략 신호 조회(`/paper/accounts/{id}/signals/{종목}`),
과거 재생 계좌의 시계 이동(`/paper/accounts/{id}/advance`)."""

import uuid
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, Query, Response, status
from pydantic import AwareDatetime
from sqlalchemy.orm import Session

from frontier_analytics.api.schemas import (
    BacktestOut,
    BacktestRequest,
    ComparisonOut,
    EquityHistoryOut,
    AllocationPut,
    PaperAccountCreate,
    PaperAccountOut,
    PaperOrderCreate,
    PaperOrderOut,
    PaperPositionOut,
    PortfolioBacktestRequest,
    ReplayAdvance,
    ReserveOut,
    ReservePut,
    SelectionOut,
    StrategySignalOut,
    WalkForwardRequest,
    WithdrawalCreate,
    CashFlowOut,
    CashFlowRecord,
    DepositCreate,
)
from frontier_analytics.backtest import service as backtests
from frontier_analytics.backtest.engine import CostModel
from frontier_analytics.db import get_session
from frontier_analytics.errors import DomainError, to_http
from frontier_analytics.instruments.service import instrument_names
from frontier_analytics.paper_trading import allocation, comparison, replay, reserve, selections
from frontier_analytics.paper_trading import service as paper
from frontier_analytics.paper_trading import snapshots
from frontier_analytics.paper_trading.models import PaperAccount, PaperCashFlow
from frontier_analytics.paper_trading.service import PAPER_COSTS
from frontier_analytics.paper_trading.strategy_runner import run_strategy, strategy_signal
from frontier_analytics.providers.registry import SYNTHETIC_SOURCES

router = APIRouter(prefix="/api/v1", tags=["research"])
SessionDep = Annotated[Session, Depends(get_session)]


@router.post("/backtests", response_model=BacktestOut, status_code=status.HTTP_201_CREATED)
def create_backtest(body: BacktestRequest, session: SessionDep):
    """동기 실행 후 결과를 반환한다 (오래 걸리는 작업은 `POST /api/v1/jobs` 사용)."""
    costs = CostModel(**body.costs.model_dump())
    try:
        return backtests.run_and_store(
            session, body.instrument_id, body.strategy, body.params, body.start, body.end, body.data_source,
            body.initial_cash, costs, SYNTHETIC_SOURCES,
        )
    except DomainError as exc:
        raise to_http(exc)


@router.post("/backtests/walk-forward", response_model=BacktestOut, status_code=status.HTTP_201_CREATED)
def create_walk_forward(body: WalkForwardRequest, session: SessionDep):
    """학습 구간 최적화 → 미사용 구간 검증을 굴려 가며 실행한다 (동기 실행)."""
    costs = CostModel(**body.costs.model_dump())
    try:
        return backtests.run_walk_forward_and_store(
            session, body.instrument_id, body.strategy, body.param_grid, body.start, body.end, body.data_source,
            body.train_bars, body.test_bars, body.objective, body.initial_cash, costs, SYNTHETIC_SOURCES,
        )
    except DomainError as exc:
        raise to_http(exc)


@router.post("/backtests/portfolio", response_model=BacktestOut, status_code=status.HTTP_201_CREATED)
def create_portfolio_backtest(body: PortfolioBacktestRequest, session: SessionDep):
    """다종목 동일 비중 백테스트 (리밸런싱 주기 N 거래일, 벤치마크 동일 비중 보유)."""
    costs = CostModel(**body.costs.model_dump())
    try:
        return backtests.run_portfolio_and_store(
            session, body.instrument_ids, body.strategy, body.params, body.start, body.end, body.data_source,
            body.initial_cash, costs, body.rebalance_every, SYNTHETIC_SOURCES,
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
    value = paper.valuation(session, account, SYNTHETIC_SOURCES, account.replay_clock)
    return PaperAccountOut(
        id=account.id, name=account.name, currency=account.currency, initial_cash=account.initial_cash,
        cash=account.cash, allow_synthetic=account.allow_synthetic, purpose=account.purpose,
        strategy=account.strategy, strategy_params=account.strategy_params or {},
        instrument_ids=account.instrument_ids or [], data_source=account.data_source,
        comparison_group=account.comparison_group, replay_clock=account.replay_clock, strategy_state=account.strategy_state,
        allocation=allocation.breakdown(session, account, value),
        withdrawn=account.withdrawn, reserved_cash=account.reserved_cash, reserve_note=account.reserve_note,
        available_cash=max(account.cash - account.reserved_cash, Decimal(0)),
        reserve_shortfall=max(account.reserved_cash - account.cash, Decimal(0)),
        market_value=value["market_value"], equity=value["equity"], return_=value["return"],
        positions=[PaperPositionOut(**p) for p in value["positions"]],
        performance=paper.performance(session, account.id), created_at=account.created_at,
    )


@router.post("/paper/accounts", response_model=PaperAccountOut, status_code=status.HTTP_201_CREATED,
             response_model_by_alias=True)
def create_account(body: PaperAccountCreate, session: SessionDep):
    try:
        account = paper.create_account(
            session, body.name, body.currency, body.initial_cash, body.allow_synthetic, body.purpose,
            body.strategy, body.strategy_params, body.instrument_ids, body.data_source,
            body.comparison_group, body.replay_start,
        )
    except DomainError as exc:
        raise to_http(exc)
    return _account_out(session, account)


@router.get("/paper/accounts", response_model=list[PaperAccountOut], response_model_by_alias=True)
def list_accounts(session: SessionDep, replay_only: Annotated[bool, Query(alias="replay")] = False):
    """모의 계좌와 평가액·수익률 (전략별 성과 비교용, 수익률 내림차순). 과거 재생 계좌는 replay=true일 때만 준다."""
    accounts = [_account_out(session, a) for a in paper.list_accounts(session, replay_only)]
    return sorted(accounts, key=lambda a: a.return_, reverse=True)


@router.put("/paper/accounts/{account_id}/reserve", response_model=ReserveOut, response_model_by_alias=True)
def put_reserve(account_id: uuid.UUID, body: ReservePut, session: SessionDep):
    """출금 예정 금액을 정한다(0이면 해제). 이 금액은 매수에 쓰지 않고, 현금이 모자라면 보유 종목을 비중대로 파는 가상 주문을 낸다."""
    try:
        account, orders = reserve.set_reserve(session, account_id, body.amount, body.note, PAPER_COSTS, SYNTHETIC_SOURCES)
    except DomainError as exc:
        raise to_http(exc)
    return ReserveOut(account=_account_out(session, account), orders=orders)


@router.put("/paper/accounts/{account_id}/allocation", response_model=PaperAccountOut, response_model_by_alias=True)
def put_allocation(account_id: uuid.UUID, body: AllocationPut, session: SessionDep):
    """mix 계좌의 투자방식별 비율을 바꾼다. 보유는 다음에 전 종목 시세가 들어올 때, 단타 몫은 다음 거래일부터 맞춘다."""
    try:
        account = allocation.set_weights(session, account_id, dict(body.weights))
    except DomainError as exc:
        raise to_http(exc)
    return _account_out(session, account)


@router.post("/paper/accounts/{account_id}/withdrawals", response_model=CashFlowOut, status_code=status.HTTP_201_CREATED,
             response_model_by_alias=True)
def post_withdrawal(account_id: uuid.UUID, body: WithdrawalCreate, session: SessionDep,
                    idempotency_key: Annotated[str | None, Header(max_length=200)] = None):
    """CEO가 실제로 출금한 금액을 모의 계좌의 현금에서 뺀다. 이 프로그램이 돈을 옮기지는 않는다. 수익률은 출금의 영향을 빼고 계산한다."""
    try:
        account, done = reserve.withdraw(session, account_id, body.amount, body.note, SYNTHETIC_SOURCES, idempotency_key)
    except DomainError as exc:
        raise to_http(exc)
    return _cash_flow_out(session, account, done)


def _cash_flow_out(session: Session, account: PaperAccount, flow: PaperCashFlow) -> CashFlowOut:
    return CashFlowOut(id=flow.id, kind=flow.kind, amount=flow.amount, recorded_at=flow.recorded_at, account=_account_out(session, account))


@router.get("/paper/accounts/{account_id}/cash-flows", response_model=list[CashFlowRecord])
def list_cash_flows(account_id: uuid.UUID, session: SessionDep, limit: Annotated[int, Query(ge=1, le=500)] = 100):
    """계좌에 넣고 뺀 돈의 기록 (최근부터)."""
    try:
        return reserve.list_cash_flows(session, account_id, limit)
    except DomainError as exc:
        raise to_http(exc)


@router.post("/paper/accounts/{account_id}/deposits", response_model=CashFlowOut, status_code=status.HTTP_201_CREATED,
             response_model_by_alias=True)
def post_deposit(account_id: uuid.UUID, body: DepositCreate, session: SessionDep,
                 idempotency_key: Annotated[str | None, Header(max_length=200)] = None):
    """계좌에 더 넣은 돈을 모의 계좌의 현금에 더한다. 수익률은 입금의 영향을 빼고 계산한다."""
    try:
        account, done = reserve.deposit(session, account_id, body.amount, body.note, SYNTHETIC_SOURCES, idempotency_key)
    except DomainError as exc:
        raise to_http(exc)
    return _cash_flow_out(session, account, done)


@router.post("/paper/accounts/{account_id}/run-strategy", response_model=dict)
def run_account_strategy(account_id: uuid.UUID, session: SessionDep):
    """계좌에 연결된 전략으로 오늘 신호를 계산해 목표 비중에 맞춘 가상 주문을 낸다 (같은 기준일 재실행 시 중복 없음)."""
    try:
        return run_strategy(session, account_id, PAPER_COSTS, SYNTHETIC_SOURCES)
    except DomainError as exc:
        raise to_http(exc)


@router.get("/paper/accounts/{account_id}/signals/{instrument_id}", response_model=StrategySignalOut)
def get_signal(account_id: uuid.UUID, instrument_id: str, as_of: AwareDatetime, session: SessionDep):
    """계좌에 연결된 전략이 as_of까지의 자료로 내는 신호. 주문을 내지 않는다."""
    try:
        return strategy_signal(session, account_id, instrument_id, as_of, SYNTHETIC_SOURCES)
    except DomainError as exc:
        raise to_http(exc)


@router.post("/paper/accounts/{account_id}/advance", response_model=PaperAccountOut, response_model_by_alias=True)
def advance_replay(account_id: uuid.UUID, body: ReplayAdvance, session: SessionDep):
    """과거 재생 계좌의 가상 시계를 옮긴다. 그 사이의 대기 주문 체결·전략 실행·일일 평가액이 기록된다."""
    try:
        return _account_out(session, replay.advance(session, account_id, body.to, PAPER_COSTS, SYNTHETIC_SOURCES))
    except DomainError as exc:
        raise to_http(exc)


@router.get("/paper/accounts/{account_id}", response_model=PaperAccountOut, response_model_by_alias=True)
def get_account(account_id: uuid.UUID, session: SessionDep):
    try:
        return _account_out(session, paper.get_account(session, account_id))
    except DomainError as exc:
        raise to_http(exc)


@router.get("/paper/accounts/{account_id}/equity", response_model=EquityHistoryOut)
def equity_history(account_id: uuid.UUID, session: SessionDep):
    """일일 평가액 기록과 벤치마크 비교 (기록은 daily_pipeline 작업이 남긴다)."""
    try:
        return snapshots.equity_history(session, account_id, SYNTHETIC_SOURCES)
    except DomainError as exc:
        raise to_http(exc)


@router.get("/paper/accounts/{account_id}/orders", response_model=list[PaperOrderOut])
def list_orders(account_id: uuid.UUID, session: SessionDep, limit: Annotated[int, Query(ge=1, le=500)] = 100):
    try:
        orders = paper.list_orders(session, account_id, limit)
    except DomainError as exc:
        raise to_http(exc)
    names = instrument_names(session, (o.instrument_id for o in orders))
    return [PaperOrderOut.model_validate(o).model_copy(update={"name": names.get(o.instrument_id)}) for o in orders]


@router.get("/paper/accounts/{account_id}/selections", response_model=list[SelectionOut])
def list_selections(account_id: uuid.UUID, session: SessionDep):
    """전 종목 규칙 계좌가 달마다 고른 종목과 피한 종목의 이후 수익률 비교 (최근 선정부터)."""
    try:
        return selections.selection_history(session, account_id)
    except DomainError as exc:
        raise to_http(exc)


@router.get("/paper/comparison", response_model=ComparisonOut, response_model_by_alias=True)
def compare_accounts(
    session: SessionDep,
    currency: Literal["KRW", "USD"] = "KRW",
    account_id: Annotated[list[uuid.UUID] | None, Query(max_length=20)] = None,
    include_synthetic: bool = False,
    replay_only: Annotated[bool, Query(alias="replay")] = False,
):
    """비교 그룹 계좌(또는 지정한 계좌)와 시장 지수를 같은 구간으로 비교한다."""
    try:
        return comparison.compare(session, currency, account_id or (), include_synthetic, replay_only)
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
    req = paper.OrderRequest(body.account_id, body.instrument_id, body.side, body.quantity, body.client_ref, body.fill_timing,
                             body.as_of)
    place = replay.place_replay_order if body.as_of else paper.place_order
    try:
        order, created = place(session, req, PAPER_COSTS, SYNTHETIC_SOURCES, idempotency_key)
    except DomainError as exc:
        raise to_http(exc)
    if not created:
        response.status_code = status.HTTP_200_OK
    return order
