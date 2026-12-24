"""모의 계좌 스키마: 계좌·주문·보유, 과거 재생 비교, 전략 신호, 계좌 비교, 평가액 기록."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Any, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints, model_validator

from frontier_analytics.api.schemas.common import DecimalStr
from frontier_analytics.api.schemas.research import AccountStrategyName, StrategyName


# 비교 그룹: 정량, AI 단독, 정량+AI, 장기 기억 추가, 직원 협업 추가
ComparisonGroup = Literal["quant", "ai", "quant_ai", "ai_memory", "ai_team"]


class PaperAccountCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    currency: Literal["KRW", "USD"]
    initial_cash: Decimal = Field(gt=0)
    allow_synthetic: bool = False
    purpose: str | None = Field(default=None, max_length=1000)
    # 전략 계좌 (선택): 전략·파라미터·대상 종목·신호용 일봉 출처. market_pick은 instrument_ids를 비운다
    strategy: AccountStrategyName | None = None
    strategy_params: dict[str, Any] = Field(default_factory=dict)
    instrument_ids: list[str] = Field(default_factory=list, max_length=30)
    data_source: str | None = Field(default=None, max_length=50)
    comparison_group: ComparisonGroup | None = None
    # 있으면 이 시각부터 시작하는 과거 재생 전용 계좌를 만든다
    replay_start: AwareDatetime | None = None

    @model_validator(mode="after")
    def _unique_instruments(self):
        if len(set(self.instrument_ids)) != len(self.instrument_ids):
            raise ValueError("instrument_ids must be unique")
        return self


class ReplayStrategyCase(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=45)]
    strategy: StrategyName
    params: dict[str, Any] = Field(default_factory=dict)


class ReplayComparisonInput(BaseModel):
    """같은 가상 시계·시세·자본으로 계좌를 비교하는 요청의 공통 항목."""

    currency: Literal["KRW", "USD"]
    start: date
    end: date
    data_source: str = Field(min_length=1, max_length=50)
    initial_cash: Decimal = Field(gt=0, max_digits=20, decimal_places=6)
    instrument_ids: list[str] = Field(min_length=1, max_length=30)
    allow_synthetic: bool = False

    @model_validator(mode="after")
    def _comparison_inputs(self):
        if self.end <= self.start:
            raise ValueError("end must be after start")
        if len(set(self.instrument_ids)) != len(self.instrument_ids):
            raise ValueError("instrument_ids must be unique")
        return self


class ReplayStrategyComparisonRequest(ReplayComparisonInput):
    """같은 가상 시계·시세·자본에서 비교할 규칙 전략 묶음."""

    strategies: list[ReplayStrategyCase] = Field(min_length=2, max_length=8)

    @model_validator(mode="after")
    def _unique_cases(self):
        if len({case.name.casefold() for case in self.strategies}) != len(self.strategies):
            raise ValueError("strategy case names must be unique")
        return self


class ReplayDecisionComparisonRequest(ReplayComparisonInput):
    """지수·정량·AI·정량+AI 계좌와 재생 이벤트 준비 요청. comparison_id가 같으면 같은 계좌와 이벤트를 돌려준다."""

    comparison_id: uuid.UUID
    strategy: StrategyName
    params: dict[str, Any] = Field(default_factory=dict)
    # 판단을 시작시킬 이벤트. disclosure는 저장된 공시 중 중요 분류의 새 사건만 쓴다
    event_types: list[Literal["price_jump", "volume_spike", "disclosure"]] = Field(
        default=["price_jump", "volume_spike"], min_length=1, max_length=3)
    # 이벤트가 이보다 많으면 일부만 쓰지 않고 거절한다 (이벤트마다 AI 호출이 생긴다)
    max_events: int = Field(default=50, ge=1, le=200)


class ReplayDecisionAccounts(BaseModel):
    # 시장 ETF 일봉이 같은 출처에 없으면 null
    index: uuid.UUID | None
    quant: uuid.UUID
    ai: uuid.UUID
    quant_ai: uuid.UUID


class ReplayDecisionComparisonOut(BaseModel):
    replay_run_id: uuid.UUID
    start_at: datetime
    end_at: datetime
    synthetic: bool
    accounts: ReplayDecisionAccounts
    # market-event v1 계약 형식. 가상 시각 순서이며 outbox로 보내지 않는다
    events: list[dict[str, Any]]
    warnings: list[dict[str, Any]]


class StrategySignalOut(BaseModel):
    instrument_id: str
    strategy: str
    # 목표 비중(0~1, 종목 몫 안에서의 비율). 대기 규칙으로 주문을 쉬면 null
    signal: DecimalStr | None
    # 계좌에 연결된 종목 수. 종목 하나의 몫은 1/instruments
    instruments: int
    as_of_trade_date: date
    data_source: str
    warnings: list[dict[str, Any]]


class PaperPositionOut(BaseModel):
    instrument_id: str
    name: str | None = None
    quantity: int
    avg_price: DecimalStr
    last_price: DecimalStr
    price_date: date | None
    market_value: DecimalStr
    unrealized_pnl: DecimalStr


class AllocationPart(BaseModel):
    """한 계좌 안의 투자방식 하나. weight는 목표 비율(%), actual은 지금 비율(%), profit은 지금까지의 손익(현금은 None)."""

    key: str
    label: str
    weight: int
    value: Decimal
    actual: Decimal
    profit: Decimal | None


class AllocationPut(BaseModel):
    """투자방식별 비율(%). 빠진 방식은 0, 나머지는 현금."""

    weights: dict[Literal["index", "market_pick", "day_trade", "issue"], int]


class PaperAccountOut(BaseModel):
    id: uuid.UUID
    name: str
    currency: str
    initial_cash: DecimalStr
    cash: DecimalStr
    allow_synthetic: bool
    purpose: str | None
    strategy: str | None = None
    strategy_params: dict[str, Any] = Field(default_factory=dict)
    instrument_ids: list[str] = Field(default_factory=list)
    data_source: str | None = None
    comparison_group: ComparisonGroup | None = None
    # 과거 재생 계좌의 가상 현재 시각. 평가액도 이 시각 기준이다 (일반 계좌는 null)
    replay_clock: datetime | None = None
    # 출금 예정 금액(매수에 쓰지 않는 현금), 매수에 쓸 수 있는 현금, 출금 예정 금액에 모자란 현금
    reserved_cash: DecimalStr = Decimal(0)
    reserve_note: str | None = None
    available_cash: DecimalStr = Decimal(0)
    # 지금까지의 출금 - 입금 (더 넣었으면 음수). return은 입출금의 영향을 뺀 수익률이다
    withdrawn: DecimalStr = Decimal(0)
    reserve_shortfall: DecimalStr = Decimal(0)
    # 전략의 마지막 실행 기록. 전 종목 규칙 계좌는 고른 종목(picked)과 피한 종목·이유(excluded)를 담는다
    strategy_state: dict[str, Any] | None = None
    # mix 계좌의 투자방식별 몫 (다른 계좌는 None)
    allocation: list[AllocationPart] | None = None
    market_value: DecimalStr
    equity: DecimalStr
    return_: DecimalStr = Field(serialization_alias="return")
    positions: list[PaperPositionOut]
    # 체결 기록 기준 성과: 청산 수·승률·거래당 기대수익·손익비·실현손익
    performance: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime


class SelectionOut(BaseModel):
    """전 종목 규칙 계좌의 선정 한 번과 그 뒤 성적. 수익률은 종목별 같은 비중 평균이며 비용을 빼지 않는다."""

    trade_date: date
    # 수익률을 잰 기간 (살 수 있었던 첫 장의 시가 ~ 다음 선정일 또는 최근 일봉의 종가). 아직 잴 수 없으면 null
    start: date | None
    end: date | None
    # 다음 선정이 없어 아직 진행 중인 기간
    ongoing: bool
    # 하락장이라 새로 담지 않은 달
    resting: bool
    picked: int
    picked_priced: int
    picked_return: float | None
    excluded: int
    excluded_priced: int
    excluded_return: float | None
    # 고른 종목 - 피한 종목. 양수면 그 기간에는 피한 것이 도움이 됐다
    difference: float | None
    # 피한 이유별 종목 수와 평균 수익률
    by_reason: dict[str, dict[str, Any]]


class ReservePut(BaseModel):
    """출금 예정 금액. 0이면 해제한다."""

    amount: Decimal = Field(ge=0, max_digits=18, decimal_places=2)
    note: str | None = Field(default=None, max_length=200)


class WithdrawalCreate(BaseModel):
    """실제로 출금한 금액. 비우면 출금 예정 금액 전부."""

    amount: Decimal | None = Field(default=None, gt=0, max_digits=18, decimal_places=2)
    note: str | None = Field(default=None, max_length=200)


class DepositCreate(BaseModel):
    """계좌에 더 넣은 금액."""

    amount: Decimal = Field(gt=0, max_digits=18, decimal_places=2)
    note: str | None = Field(default=None, max_length=200)


class CashFlowRecord(BaseModel):
    """입출금 기록 한 건."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    kind: Literal["withdrawal", "deposit"]
    amount: DecimalStr
    # 기록 직전의 평가액
    equity_before: DecimalStr
    note: str | None
    recorded_at: datetime


class CashFlowOut(BaseModel):
    id: uuid.UUID
    kind: Literal["withdrawal", "deposit"]
    amount: DecimalStr
    recorded_at: datetime
    account: PaperAccountOut


class ReserveOut(BaseModel):
    account: PaperAccountOut
    # 모자란 현금을 마련하려고 낸 가상 매도 주문 (다음 장 시가 체결)
    orders: list[dict[str, Any]]


class PaperOrderCreate(BaseModel):
    account_id: uuid.UUID
    instrument_id: str = Field(min_length=1, max_length=40)
    side: Literal["buy", "sell"]
    quantity: int = Field(gt=0, le=10_000_000)
    client_ref: str | None = Field(default=None, max_length=200)
    # next_open이면 pending으로 접수하고 다음 장 시가로 체결한다. 같은 키로 다시 요청하면 현재 상태를 준다
    fill_timing: Literal["last_close", "next_open"] = "last_close"
    # 과거 재생 계좌의 가상 주문 시각
    as_of: AwareDatetime | None = None

    @model_validator(mode="after")
    def _replay_fills_at_open(self):
        if self.as_of is not None and self.fill_timing != "next_open":
            raise ValueError("as_of requires fill_timing next_open")
        return self


class ReplayAdvance(BaseModel):
    """가상 시계를 옮길 시각. 현재 시계보다 이르면 아무 일도 하지 않는다."""

    to: AwareDatetime


class PaperOrderOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    account_id: uuid.UUID
    instrument_id: str
    # 목록 조회에서만 채운다
    name: str | None = None
    side: str
    quantity: int
    # 거래량 한도로 일부만 체결되면 status는 partially_filled이고 나머지는 취소된다
    filled_quantity: int
    status: Literal["pending", "filled", "partially_filled", "rejected"]
    # intraday: 단타 계좌가 1분봉으로 체결한 주문
    fill_timing: Literal["last_close", "next_open", "intraday"]
    # 주문할 때 알 수 있었던 마지막 종가
    reference_price: DecimalStr | None
    reference_date: date | None
    fill_price: DecimalStr | None
    fee: DecimalStr
    tax: DecimalStr
    price_date: date | None
    price_source: str | None
    reject_reason: str | None
    client_ref: str | None
    created_at: datetime


class ComparedAccountOut(BaseModel):
    account_id: uuid.UUID
    name: str
    comparison_group: ComparisonGroup | None
    strategy: str | None
    start_equity: DecimalStr
    end_equity: DecimalStr
    return_: DecimalStr = Field(serialization_alias="return")
    max_drawdown: float
    market_excess_return: DecimalStr | None
    # 구간 안에서 체결된 주문 수와 수수료·세금 합계
    orders: int
    trading_costs: DecimalStr
    # 주문 당시 가격보다 평균 얼마나 불리하게 체결됐는지 (다음 장 시가 주문만, 슬리피지 포함)
    avg_delay_cost: DecimalStr | None


class MarketReturnOut(BaseModel):
    instrument_id: str
    return_: DecimalStr = Field(serialization_alias="return")


class ExcludedAccountOut(BaseModel):
    account_id: uuid.UUID
    name: str
    reason: str


class ComparisonOut(BaseModel):
    """모든 계좌에 평가액 기록이 있는 날짜만 비교한다. 그런 날이 2일보다 적으면 accounts가 비어 있다."""

    currency: str
    start: date | None
    end: date | None
    days: int
    market: MarketReturnOut | None
    accounts: list[ComparedAccountOut]
    excluded: list[ExcludedAccountOut]


class EquityPointOut(BaseModel):
    date: date
    equity: DecimalStr
    cash: DecimalStr
    market_value: DecimalStr
    # 그때까지의 출금 - 입금과, 돈을 넣거나 빼지 않았다면의 평가액 (수익률은 이 값으로 계산한다)
    withdrawn: DecimalStr = Decimal(0)
    adjusted_equity: DecimalStr | None = None
    benchmark_equity: DecimalStr | None
    market_trade_date: date | None = None
    market_source: str | None = None
    market_return: DecimalStr | None = None
    market_excess_return: DecimalStr | None = None


class EquityHistoryOut(BaseModel):
    account_id: uuid.UUID
    points: list[EquityPointOut]
    # 첫 스냅샷 이후 수익률·최대 낙폭, 동일 비중 보유(비용 미반영) 대비 초과수익
    metrics: dict[str, Any]
    market_benchmark_id: str | None = None
