"""시장 자료 스키마: 일봉, 수집 요청·기록, 공급자, 이벤트·재생, 가격 조정, 재무·배당·가치평가, 시장 요약·상태, 스크리닝,
경제지표, 뉴스, 거래일."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator, model_validator

from frontier_analytics.api.schemas.common import DecimalStr, _round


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


class DataStatusOut(BaseModel):
    """출처·통화별 일봉이 어디까지 들어왔는지."""

    source: str
    currency: str
    synthetic: bool
    last_trade_date: date | None
    # 마지막 날짜에 일봉이 있는 종목 수
    instruments: int
    # 지금쯤 들어와 있어야 하는 가장 최근 거래일
    expected_trade_date: date | None
    # last_trade_date 다음부터 expected_trade_date까지 빠진 거래일 수
    missing_sessions: int


class DataQualityOut(BaseModel):
    """최근 거래일 일봉의 점검 결과. issues가 비어 있으면 이상이 없다."""

    source: str
    last_trade_date: date | None
    days_checked: int
    # code: count_drop(종목 수 급감) | bad_prices(말이 안 되는 가격) | big_moves(설명되지 않는 31% 초과 변동)
    issues: list[dict[str, Any]]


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


class MarketBarsIngestRequest(BaseModel):
    """국내 전 종목 일봉 수집 입력. 마지막으로 저장한 날 다음부터 이어 받는다."""

    provider: Literal["data_go_kr"] = "data_go_kr"
    max_days: int = Field(default=2500, ge=1, le=5000, description="이번 작업에서 받을 최대 거래일 수")


class MinuteBarsIngestRequest(BaseModel):
    """오늘의 1분봉 수집 입력. instrument_ids를 비우면 단타 계좌들이 오늘 보는 종목(계좌가 없으면 거래대금 상위 30종목)을 받는다."""

    provider: Literal["kis", "fixture"] = "kis"
    instrument_ids: list[str] = Field(default_factory=list, max_length=100)


class MinuteBarsOut(BaseModel):
    source: str
    days: int
    first_bar_at: datetime
    last_bar_at: datetime
    instruments: int


class ListedSharesIngestRequest(BaseModel):
    """이미 받은 일봉 기간의 상장주식수를 달마다 하루씩 채운다. 끝낸 달 다음부터 이어 받는다."""

    provider: Literal["data_go_kr"] = "data_go_kr"
    max_months: int = Field(default=120, ge=1, le=240, description="이번 작업에서 받을 최대 달 수")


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

    # 값을 주면 instrument_ids 대신 국내 상장 보통주를 종목 ID 순으로 이 위치부터 200개 수집한다 (전 종목을 나눠 받을 때)
    listed_offset: int | None = Field(default=None, ge=0, exclude_if=lambda value: value is None)

    @model_validator(mode="after")
    def _dart_share_option(self):
        if not self.include_share_counts and self.provider != "opendart":
            raise ValueError("include_share_counts=false requires provider=opendart")
        if self.listed_offset is not None and self.instrument_ids:
            raise ValueError("listed_offset cannot be combined with instrument_ids")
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


class CalendarDayOut(BaseModel):
    calendar: str
    date: date
    is_session: bool
