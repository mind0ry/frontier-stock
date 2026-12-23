"""시세·수집·공급자·이벤트·백테스트·모의투자 API 요청/응답 스키마. 금액은 소수점 오차 방지를 위해 문자열(Decimal)로 직렬화한다."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Any, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, PlainSerializer, StringConstraints, field_validator, model_validator

from frontier_analytics.instruments.calendar import CALENDAR_TIMEZONE

# Decimal 금액을 JSON에서 문자열로 내보낸다 (예: "70000", "190.25").
DecimalStr = Annotated[Decimal, PlainSerializer(lambda v: format(v.normalize(), "f"), return_type=str, when_used="json")]


class DailyBarOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    instrument_id: str
    trade_date: date
    open: DecimalStr
    high: DecimalStr
    low: DecimalStr
    close: DecimalStr
    volume: int
    currency: str
    adjusted: bool
    source: str
    available_at: datetime
    observed_at: datetime
    revision: int


class DailyBarsResponse(BaseModel):
    instrument_id: str
    as_of: datetime | None
    bars: list[DailyBarOut]


class DailyBarIngestRequest(BaseModel):
    provider: str = Field(min_length=1, max_length=50)
    instrument_ids: list[str] = Field(min_length=1, max_length=200)
    start: date
    end: date

    @model_validator(mode="after")
    def _range(self):
        if self.end < self.start:
            raise ValueError("end must not be before start")
        if (self.end - self.start).days > 366 * 10:
            raise ValueError("range must be 10 years or less")
        return self


class InstrumentIngestRequest(BaseModel):
    provider: str = Field(min_length=1, max_length=50)


class IngestionRunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    provider: str
    dataset: str
    params: dict[str, Any]
    status: str
    rows_received: int
    rows_stored: int
    rows_rejected: int
    events_detected: int
    issues: list[dict[str, Any]]
    error: str | None
    started_at: datetime
    finished_at: datetime | None


class ProviderOut(BaseModel):
    name: str
    description: str
    markets: list[str]
    datasets: list[str]
    synthetic: bool
    requires_api_key: bool
    delay: str
    rate_limit: str
    storage_allowed: str
    automated_trading_allowed: str
    verified: bool
    implemented: bool
    # 필요한 키·설정이 있어 지금 호출할 수 있는지
    configured: bool
    notes: str


class ReplayRequest(BaseModel):
    instrument_ids: list[str] = Field(min_length=1, max_length=50)
    start: date
    end: date
    data_source: str = Field(min_length=1, max_length=50)
    # false면 타임라인만 만들고 core로 보내지 않는다 (미리보기)
    publish: bool = True


class ReplayRunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    instrument_ids: list[str]
    start: date
    end: date
    data_source: str
    status: str
    events_total: int
    timeline: list[dict[str, Any]]
    created_at: datetime
    finished_at: datetime | None


class MarketEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    event_id: uuid.UUID
    type: str
    instrument_id: str
    trade_date: date
    occurred_at: datetime
    available_at: datetime
    data_source: str
    synthetic: bool
    payload: dict[str, Any]
    created_at: datetime


StrategyName = Literal["sma_cross", "buy_and_hold", "momentum", "mean_reversion", "capital_raise_pause"]


class CostsIn(BaseModel):
    commission_bps: Decimal = Field(default=Decimal("1.5"), ge=0, le=100)
    slippage_bps: Decimal = Field(default=Decimal("5"), ge=0, le=500)
    sell_tax_bps: Decimal = Field(default=Decimal("18"), ge=0, le=100)
    # 하루 거래량 중 체결할 수 있는 최대 비율. null이면 제한하지 않는다
    max_volume_ratio: Decimal | None = Field(default=Decimal("0.1"), gt=0, le=1)


class BacktestRequest(BaseModel):
    instrument_id: str = Field(min_length=1, max_length=40)
    strategy: StrategyName
    params: dict[str, Any] = Field(default_factory=dict)
    start: date
    end: date
    data_source: str = Field(min_length=1, max_length=50)
    # MASTER_PROMPT 초기 자본 가정(10만원). 통화는 종목 통화를 따른다.
    initial_cash: Decimal = Field(default=Decimal("100000"), gt=0)
    costs: CostsIn = Field(default_factory=CostsIn)

    @model_validator(mode="after")
    def _range(self):
        if self.end <= self.start:
            raise ValueError("end must be after start")
        return self


class WalkForwardRequest(BaseModel):
    instrument_id: str = Field(min_length=1, max_length=40)
    strategy: Literal["sma_cross", "momentum", "mean_reversion", "capital_raise_pause"]
    # 파라미터 후보 목록 (곱집합, 최대 50조합). 예: {"short_window": [10, 20], "long_window": [50, 100]}
    param_grid: dict[str, list[Any]]
    start: date
    end: date
    data_source: str = Field(min_length=1, max_length=50)
    train_bars: int = Field(default=252, ge=20, le=2520)
    test_bars: int = Field(default=63, ge=5, le=1260)
    objective: Literal["sharpe", "total_return"] = "sharpe"
    initial_cash: Decimal = Field(default=Decimal("100000"), gt=0)
    costs: CostsIn = Field(default_factory=CostsIn)


class PortfolioBacktestRequest(BaseModel):
    instrument_ids: list[str] = Field(min_length=2, max_length=30)
    strategy: StrategyName
    params: dict[str, Any] = Field(default_factory=dict)
    start: date
    end: date
    data_source: str = Field(min_length=1, max_length=50)
    initial_cash: Decimal = Field(default=Decimal("10000000"), gt=0)
    rebalance_every: int = Field(default=5, ge=1, le=252)
    costs: CostsIn = Field(default_factory=CostsIn)

    @model_validator(mode="after")
    def _rules(self):
        if self.end <= self.start:
            raise ValueError("end must be after start")
        if len(set(self.instrument_ids)) != len(self.instrument_ids):
            raise ValueError("instrument_ids must be unique")
        return self


class BacktestOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    kind: str
    strategy: str
    strategy_version: str
    params: dict[str, Any]
    instrument_id: str
    start: date
    end: date
    data_source: str
    synthetic: bool
    initial_cash: DecimalStr
    costs: dict[str, Any]
    status: str
    metrics: dict[str, Any]
    benchmark_metrics: dict[str, Any]
    equity: list[Any]
    trades: list[Any]
    error: str | None
    created_at: datetime
    finished_at: datetime | None


# 비교 그룹: 정량, AI 단독, 정량+AI, 장기 기억 추가, 직원 협업 추가
ComparisonGroup = Literal["quant", "ai", "quant_ai", "ai_memory", "ai_team"]


class PaperAccountCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    currency: Literal["KRW", "USD"]
    initial_cash: Decimal = Field(gt=0)
    allow_synthetic: bool = False
    purpose: str | None = Field(default=None, max_length=1000)
    # 전략 계좌 (선택): 전략·파라미터·대상 종목·신호용 일봉 출처
    strategy: StrategyName | None = None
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
    quantity: int
    avg_price: DecimalStr
    last_price: DecimalStr
    price_date: date | None
    market_value: DecimalStr
    unrealized_pnl: DecimalStr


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
    market_value: DecimalStr
    equity: DecimalStr
    return_: DecimalStr = Field(serialization_alias="return")
    positions: list[PaperPositionOut]
    # 체결 기록 기준 성과: 청산 수·승률·거래당 기대수익·손익비·실현손익
    performance: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime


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
    side: str
    quantity: int
    # 거래량 한도로 일부만 체결되면 status는 partially_filled이고 나머지는 취소된다
    filled_quantity: int
    status: Literal["pending", "filled", "partially_filled", "rejected"]
    fill_timing: Literal["last_close", "next_open"]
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


def _round(value: Decimal | None, places: str = "0.000001") -> Decimal | None:
    return None if value is None else value.quantize(Decimal(places))


class PriceAdjustmentOut(BaseModel):
    """기준일 이전 가격에 ratio를 곱하면 이후 가격과 비교할 수 있다 (50:1 액면분할 = 0.02)."""

    ex_date: date
    ratio: DecimalStr


class FinancialsOut(BaseModel):
    """보고서 1건. 손익은 회계연도 시작부터 months개월 누적값이고 성장률은 전년 같은 기간 대비다."""

    report_id: str
    source: str
    period_end: date
    months: int
    basis: str
    currency: str
    available_at: datetime
    revenue: DecimalStr | None
    operating_income: DecimalStr | None
    net_income: DecimalStr | None
    assets: DecimalStr | None
    liabilities: DecimalStr | None
    equity: DecimalStr | None
    revenue_growth: DecimalStr | None
    operating_income_growth: DecimalStr | None
    operating_margin: DecimalStr | None
    debt_ratio: DecimalStr | None


class CashDividendPut(BaseModel):
    """배당락일에 귀속되는 주당 세전 현금배당 합계와 확인한 출처."""

    pay_date: date
    amount_per_share: Decimal = Field(gt=0, max_digits=20, decimal_places=6)
    source: str = Field(min_length=1, max_length=50)
    source_ref: str = Field(min_length=1, max_length=500)
    available_at: AwareDatetime
    synthetic: bool = False


class CashDividendOut(CashDividendPut):
    model_config = ConfigDict(from_attributes=True)

    instrument_id: str
    ex_date: date
    currency: str
    amount_per_share: DecimalStr
    observed_at: datetime


class ValuationOut(BaseModel):
    """공시 유통 주식 수에 가격 기준일까지의 분할을 반영한 시가총액 및 가치평가 비율."""

    shares_outstanding: int
    reported_shares: int
    shares_period_end: date
    shares_source: str
    shares_report_id: str
    shares_available_at: datetime
    shares_observed_at: datetime
    company_wide: bool
    market_cap: DecimalStr
    financial_period_end: date | None
    net_income_ttm: DecimalStr | None
    per: DecimalStr | None
    pbr: DecimalStr | None


class MarketContextOut(BaseModel):
    instrument_id: str
    name: str
    exchange: str
    currency: str
    asset_type: str
    as_of: datetime
    bars_used: int
    data_source: str | None
    synthetic: bool
    last_trade_date: date | None
    staleness_days: int | None
    indicators: dict[str, DecimalStr | int | None]
    recent_events: list[dict[str, Any]]
    price_adjustments: list[PriceAdjustmentOut]
    # 가장 최근 보고서와 가장 최근 연간 보고서 (같으면 1건)
    financials: list[FinancialsOut] = []
    valuation: ValuationOut | None = None

    @model_validator(mode="before")
    @classmethod
    def _round_indicators(cls, data: Any):
        if isinstance(data, dict) and isinstance(data.get("indicators"), dict):
            data = {**data, "indicators": {
                k: (_round(v) if isinstance(v, Decimal) and k not in ("close", "sma_20", "sma_60") else v)
                for k, v in data["indicators"].items()
            }}
        return data


class MarketRegimeOut(BaseModel):
    currency: str
    # 시장을 대표하는 ETF
    instrument_id: str
    as_of: datetime
    bars_used: int
    last_trade_date: date | None
    staleness_days: int | None
    data_source: str | None
    synthetic: bool
    # 일봉이 부족하면 None. high_volatility는 추세보다 우선한다
    state: Literal["bull", "bear", "sideways", "high_volatility"] | None
    since: date | None
    trend: Literal["bull", "bear", "sideways"] | None
    high_volatility: bool | None
    close_vs_sma_60: DecimalStr | None
    volatility_20d_annualized: float | None
    volatility_percentile: float | None


class ScreenerItemOut(BaseModel):
    instrument_id: str
    name: str
    last_trade_date: date
    data_source: str
    synthetic: bool
    close: DecimalStr
    avg_value_20: DecimalStr
    volume_ratio: DecimalStr | None
    return_20d: DecimalStr | None
    return_60d: DecimalStr | None
    close_vs_sma_60: DecimalStr | None
    volatility_20d_annualized: DecimalStr
    # zero_volume(최근 20일에 거래 없는 날) | price_jump(하루 50% 초과 변동)
    quality_flags: list[str]

    @field_validator("avg_value_20", "volume_ratio", "return_20d", "return_60d", "close_vs_sma_60",
                     "volatility_20d_annualized", mode="before")
    @classmethod
    def _rounded(cls, value: Any):
        return _round(value) if isinstance(value, Decimal) else value


class ScreenerOut(BaseModel):
    as_of: datetime
    currency: str
    min_avg_value: DecimalStr
    # 일봉이 있는 종목 수, 조건을 통과한 수, 이유별 제외 수(stale·short_history·quality·illiquid·filtered)
    evaluated: int
    matched: int
    excluded: dict[str, int]
    items: list[ScreenerItemOut]


JobKindName = Literal[
    "ingest_instruments", "ingest_daily_bars", "backtest", "walk_forward", "portfolio_backtest", "replay", "run_strategy",
    "daily_pipeline", "ingest_news", "ingest_financials", "ingest_macro", "replay_strategy_comparison",
    "ingest_market_bars", "pattern_study",
]


class DailyPipelineRequest(BaseModel):
    """일일 파이프라인 입력. instrument_ids가 비면 대상 전략 계좌들의 종목을 수집한다."""

    provider: str = Field(min_length=1, max_length=50)
    instrument_ids: list[str] = Field(default_factory=list, max_length=200)
    lookback_days: int = Field(default=10, ge=1, le=366)
    run_strategies: bool = True


class MarketBarsIngestRequest(BaseModel):
    """국내 전 종목 일봉 수집 입력. 마지막으로 저장한 날 다음부터 이어 받는다."""

    provider: Literal["data_go_kr"] = "data_go_kr"
    max_days: int = Field(default=2500, ge=1, le=5000, description="이번 작업에서 받을 최대 거래일 수")


class PatternStudyRequest(BaseModel):
    """전 종목 조건별 모의 매매 연구 입력."""

    data_source: str = Field(default="data_go_kr", min_length=1, max_length=50)
    horizons: list[Annotated[int, Field(ge=1, le=60)]] = Field(default=[5, 20], min_length=1, max_length=4)
    split_date: date | None = Field(default=None, description="이 날부터를 확인 기간으로 쓴다. 비우면 앞 60%에서 찾고 뒤 40%에서 확인")


class PatternStudySummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    data_source: str
    synthetic: bool
    params: dict[str, Any]
    summary: dict[str, Any]
    created_at: datetime


class PatternStudyOut(PatternStudySummary):
    results: list[dict[str, Any]]


class NewsIngestRequest(BaseModel):
    """뉴스·공시 수집 입력. instrument_ids(이벤트를 만들 관심 종목)가 비면 전략 계좌들의 종목을 쓴다."""

    provider: str = Field(min_length=1, max_length=50)
    instrument_ids: list[str] = Field(default_factory=list, max_length=200)
    lookback_days: int = Field(default=1, ge=0, le=30, description="날짜 구간을 생략했을 때만 사용")
    start: date | None = Field(default=None, exclude_if=lambda value: value is None)
    end: date | None = Field(default=None, exclude_if=lambda value: value is None)
    publish_events: bool = Field(default=True, exclude_if=lambda value: value is True,
                                 description="false면 공시·뉴스를 저장하고 분석 이벤트를 발행하지 않음")

    @model_validator(mode="after")
    def _historical_range(self):
        if self.start is None and self.end is None:
            return self
        if self.provider != "opendart" or self.start is None or self.end is None:
            raise ValueError("historical news requires provider=opendart and both start and end")
        if not 0 <= (self.end - self.start).days < 366:
            raise ValueError("historical news date range must be ordered and at most 366 days")
        return self


class FinancialsIngestRequest(BaseModel):
    """재무 데이터 수집 입력. instrument_ids가 비면 전략 계좌들의 종목을 쓴다."""

    provider: str = Field(min_length=1, max_length=50)
    instrument_ids: list[str] = Field(default_factory=list, max_length=200)
    years: int = Field(default=2, ge=1, le=10)
    include_share_counts: bool = Field(default=True, exclude_if=lambda value: value is True,
                                       description="OpenDART에서 false면 다중회사 주요계정만 받아 넓게 수집")

    @model_validator(mode="after")
    def _dart_share_option(self):
        if not self.include_share_counts and self.provider != "opendart":
            raise ValueError("include_share_counts=false requires provider=opendart")
        return self


class MacroIngestRequest(BaseModel):
    """경제지표 수집 입력. 물가의 전년 대비 상승률을 구하려면 13개월 이상이 필요하다."""

    provider: str = Field(min_length=1, max_length=50)
    lookback_days: int = Field(default=430, ge=1, le=3700)


class MacroOut(BaseModel):
    series_id: str
    name: str
    unit: str
    source: str
    synthetic: bool
    # 관측 대상 날짜 (월간 지표는 그 달 1일)
    date: date
    value: DecimalStr
    # 30일 이상 전 값과의 차이 (금리·환율)
    change_30d: DecimalStr | None
    # 전년 같은 달 대비 상승률 (물가지수)
    yoy: DecimalStr | None


class NewsItemOut(BaseModel):
    id: uuid.UUID
    kind: str
    source: str
    title: str
    url: str
    publisher: str
    category: str | None
    category_detail: str | None = None
    case_id: uuid.UUID
    instrument_ids: list[str]
    published_at: datetime
    date_only: bool
    available_at: datetime
    observed_at: datetime
    synthetic: bool


class JobCreate(BaseModel):
    kind: JobKindName
    params: dict[str, Any] = Field(description=(
        "ingest_news에서 provider=opendart와 start/end를 함께 주면 과거 공시를 수집한다. "
        "replay_strategy_comparison 입력은 ReplayStrategyComparisonRequest와 같다."
    ))


class JobSchedulePut(BaseModel):
    # 매번 같은 입력으로 다시 실행해도 의미가 있는 작업만 일정으로 등록한다
    kind: Literal["daily_pipeline", "ingest_instruments", "ingest_news", "ingest_financials", "ingest_macro", "run_strategy",
                  "ingest_market_bars"]
    params: dict[str, Any]
    weekdays: list[Annotated[int, Field(ge=0, le=6)]] = Field(default=[0, 1, 2, 3, 4], min_length=1)
    local_time: str = Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    timezone: str = Field(default="Asia/Seoul", max_length=50)
    # 지정하면 휴장일을 건너뛴다. 날짜 기준이 어긋나지 않게 timezone은 거래소 현지 시간대여야 한다
    calendar: Literal["XKRX", "XNYS"] | None = None
    enabled: bool = False

    @field_validator("timezone")
    @classmethod
    def _known_timezone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError, OSError) as exc:
            raise ValueError(f"unknown timezone {value}") from exc
        return value

    @model_validator(mode="after")
    def _calendar_matches(self):
        if self.calendar is not None:
            if self.timezone != CALENDAR_TIMEZONE[self.calendar]:
                raise ValueError(f"calendar {self.calendar} requires timezone {CALENDAR_TIMEZONE[self.calendar]}")
            if not set(self.weekdays) & set(range(5)):
                raise ValueError("calendar requires at least one weekday (0..4)")
        return self


class JobScheduleOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    kind: str
    params: dict[str, Any]
    weekdays: list[int]
    local_time: str
    timezone: str
    calendar: str | None = None
    enabled: bool
    next_run_at: datetime | None
    last_run_at: datetime | None


class CalendarDayOut(BaseModel):
    calendar: str
    date: date
    is_session: bool


class EquityPointOut(BaseModel):
    date: date
    equity: DecimalStr
    cash: DecimalStr
    market_value: DecimalStr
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


class JobOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    kind: JobKindName
    params: dict[str, Any]
    status: str
    attempts: int
    max_attempts: int
    run_after: datetime
    result: dict[str, Any] | None
    error: str | None
    trace_id: str | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
