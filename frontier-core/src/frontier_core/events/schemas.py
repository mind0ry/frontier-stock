"""이벤트 수신 API 스키마. analytics의 contracts/events/market-event-v1.schema.json, execution의 contracts/events/execution-event-v1.schema.json과 같은 필드를 받는다(계약 테스트로 확인)."""

import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

MarketEventType = Literal["price_jump", "volume_spike", "disclosure", "news"]


class MarketEventIn(BaseModel):
    event_id: uuid.UUID
    schema_version: Literal["1"]
    source_service: Literal["analytics"]
    type: MarketEventType
    instrument_id: str = Field(min_length=1, max_length=40)
    trade_date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    occurred_at: AwareDatetime
    available_at: AwareDatetime
    synthetic: bool
    data_source: str = Field(min_length=1, max_length=50)
    payload: dict[str, Any] = Field(default_factory=dict)
    trace_id: str | None = Field(default=None, max_length=64)
    # replay 확장 (선택, 하위 호환): 과거 구간 재생 이벤트와 가상 시각
    mode: Literal["observed", "replay"] = "observed"
    replay_run_id: uuid.UUID | None = None
    as_of: AwareDatetime | None = None


class OrderFinishedPayload(BaseModel):
    order_id: str = Field(min_length=1, max_length=64)
    account_id: str = Field(min_length=1, max_length=64)
    client_ref: str | None = Field(max_length=200)
    side: Literal["buy", "sell"]
    quantity: int
    status: Literal["filled", "cancelled", "rejected", "broker_rejected", "not_at_broker", "shadowed"]
    filled_quantity: int = Field(ge=0)
    avg_fill_price: str | None
    error: str | None
    violations: list[dict[str, Any]]


class AccountBlockedPayload(BaseModel):
    account_id: str = Field(min_length=1, max_length=64)
    account_name: str = Field(min_length=1, max_length=100)
    reason: str = Field(max_length=2000)


class ExecutionEventIn(BaseModel):
    event_id: uuid.UUID
    schema_version: Literal["1"]
    source_service: Literal["execution"]
    type: Literal["order_finished", "account_blocked"]
    instrument_id: str | None = Field(max_length=40)
    occurred_at: AwareDatetime
    synthetic: bool
    payload: OrderFinishedPayload | AccountBlockedPayload
    trace_id: str | None = Field(max_length=64)

    @model_validator(mode="after")
    def _payload_matches_type(self):
        expected = OrderFinishedPayload if self.type == "order_finished" else AccountBlockedPayload
        if not isinstance(self.payload, expected):
            raise ValueError(f"payload does not match {self.type}")
        return self


EventIn = Annotated[MarketEventIn | ExecutionEventIn, Field(discriminator="source_service")]


class EventReceipt(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    event_id: uuid.UUID
    type: str
    disposition: str
    task_id: uuid.UUID | None
    received_at: datetime
    duplicate: bool = False
