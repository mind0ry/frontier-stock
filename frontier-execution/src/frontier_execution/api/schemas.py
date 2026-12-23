"""execution API 요청·응답 스키마. 금액은 소수점 오차 방지를 위해 문자열(Decimal)로 직렬화한다."""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, PlainSerializer

DecimalStr = Annotated[Decimal, PlainSerializer(lambda v: format(v.normalize(), "f"), return_type=str, when_used="json")]
Currency = Literal["KRW", "USD"]
Amount = Annotated[Decimal, Field(gt=0, max_digits=20, decimal_places=6)]


class AccountCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    # 실전(live) 모드는 없다
    mode: Literal["broker_mock", "shadow"]
    currency: Currency
    initial_cash: Amount
    allow_synthetic: bool = False


class PositionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    instrument_id: str
    quantity: int
    avg_price: DecimalStr


class AccountOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    mode: str
    currency: str
    initial_cash: DecimalStr
    cash: DecimalStr
    allow_synthetic: bool
    blocked_reason: str | None
    reconciled_at: datetime | None
    created_at: datetime


class AccountDetail(AccountOut):
    positions: list[PositionOut] = Field(default_factory=list)


class PolicyCreate(BaseModel):
    currency: Currency
    max_order_amount: Amount
    max_position_amount: Amount
    max_daily_loss: Amount
    max_daily_buy_orders: int = Field(gt=0, le=1000)
    max_quote_age_days: int = Field(ge=0, le=10)
    require_market_hours: bool = True
    # 선택 한도: 비우면 적용하지 않는다
    max_volume_ratio: Decimal | None = Field(default=None, gt=0, le=1, decimal_places=6)
    max_total_loss: Amount | None = None
    approved_by: Literal["ceo"]
    note: str = Field(min_length=1, max_length=2000)


class PolicyOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    version: int
    currency: str
    max_order_amount: DecimalStr
    max_position_amount: DecimalStr
    max_daily_loss: DecimalStr
    max_daily_buy_orders: int
    max_quote_age_days: int
    require_market_hours: bool
    max_volume_ratio: DecimalStr | None
    max_total_loss: DecimalStr | None
    approved_by: str
    note: str
    created_at: datetime


class IntentCreate(BaseModel):
    account_id: uuid.UUID
    instrument_id: str = Field(pattern=r"^[A-Z]{4}:[A-Z0-9.\-]{1,20}$")
    side: Literal["buy", "sell"]
    quantity: int = Field(gt=0, le=10_000_000)
    # 비우면 시장가
    limit_price: Amount | None = None
    # 주문을 만든 쪽이 근거로 삼은 정책. 그 사이 정책이 바뀌었으면 거절된다
    policy_version: int = Field(gt=0, le=2_147_483_647)
    strategy_version: str = Field(min_length=1, max_length=100)
    client_ref: str | None = Field(default=None, max_length=200)


class IntentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    account_id: uuid.UUID
    instrument_id: str
    side: str
    quantity: int
    limit_price: DecimalStr | None
    policy_version: int
    strategy_version: str
    client_ref: str | None
    trace_id: str | None
    status: str
    violations: list[dict[str, Any]]
    quote: dict[str, Any] | None
    filled_quantity: int
    avg_fill_price: DecimalStr | None
    cancel_requested: bool
    error: str | None
    submitted_at: datetime | None
    finished_at: datetime | None
    created_at: datetime


class FillOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    broker_fill_id: str
    quantity: int
    price: DecimalStr
    fee: DecimalStr
    tax: DecimalStr
    realized_pnl: DecimalStr
    filled_at: datetime


class IntentDetail(IntentOut):
    fills: list[FillOut] = Field(default_factory=list)


class ActorReason(BaseModel):
    actor: str = Field(min_length=1, max_length=50)
    reason: str = Field(min_length=1, max_length=2000)


class KillSwitchPut(ActorReason):
    engaged: bool


class KillSwitchOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    engaged: bool
    actor: str
    reason: str
    updated_at: datetime


class AuditOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    event: str
    actor: str
    subject: str | None
    detail: dict[str, Any]
    created_at: datetime
