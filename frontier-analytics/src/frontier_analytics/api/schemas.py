"""시세·수집·공급자·이벤트·백테스트·모의투자 API 요청/응답 스키마. 금액은 소수점 오차 방지를 위해 문자열(Decimal)로 직렬화한다."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, PlainSerializer, model_validator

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
    notes: str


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


class CostsIn(BaseModel):
    commission_bps: Decimal = Field(default=Decimal("1.5"), ge=0, le=100)
    slippage_bps: Decimal = Field(default=Decimal("5"), ge=0, le=500)
    sell_tax_bps: Decimal = Field(default=Decimal("18"), ge=0, le=100)


class BacktestRequest(BaseModel):
    instrument_id: str = Field(min_length=1, max_length=40)
    strategy: Literal["sma_cross", "buy_and_hold"]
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


class BacktestOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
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


class PaperAccountCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    currency: Literal["KRW", "USD"]
    initial_cash: Decimal = Field(gt=0)
    allow_synthetic: bool = False
    purpose: str | None = Field(default=None, max_length=1000)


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
    market_value: DecimalStr
    equity: DecimalStr
    return_: DecimalStr = Field(serialization_alias="return")
    positions: list[PaperPositionOut]
    created_at: datetime


class PaperOrderCreate(BaseModel):
    account_id: uuid.UUID
    instrument_id: str = Field(min_length=1, max_length=40)
    side: Literal["buy", "sell"]
    quantity: int = Field(gt=0, le=10_000_000)
    client_ref: str | None = Field(default=None, max_length=200)


class PaperOrderOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    account_id: uuid.UUID
    instrument_id: str
    side: str
    quantity: int
    status: str
    fill_price: DecimalStr | None
    fee: DecimalStr
    tax: DecimalStr
    price_date: date | None
    price_source: str | None
    reject_reason: str | None
    client_ref: str | None
    created_at: datetime


def _round(value: Decimal | None, places: str = "0.000001") -> Decimal | None:
    return None if value is None else value.quantize(Decimal(places))


class MarketContextOut(BaseModel):
    instrument_id: str
    name: str
    exchange: str
    currency: str
    as_of: datetime
    bars_used: int
    data_source: str | None
    synthetic: bool
    last_trade_date: date | None
    staleness_days: int | None
    indicators: dict[str, DecimalStr | int | None]
    recent_events: list[dict[str, Any]]

    @model_validator(mode="before")
    @classmethod
    def _round_indicators(cls, data: Any):
        if isinstance(data, dict) and isinstance(data.get("indicators"), dict):
            data = {**data, "indicators": {
                k: (_round(v) if isinstance(v, Decimal) and k not in ("close", "sma_20", "sma_60") else v)
                for k, v in data["indicators"].items()
            }}
        return data
