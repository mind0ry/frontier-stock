"""투자 판단 API 스키마와 규칙(주문이 필요한 행동은 수량·모의 계좌 필수, 모드는 paper만)."""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Action = Literal["BUY", "ADD", "HOLD", "SELL", "WAIT"]
ORDER_ACTIONS = {"BUY": "buy", "ADD": "buy", "SELL": "sell"}


class DecisionCreate(BaseModel):
    employee_id: str = Field(min_length=1, max_length=50)
    instrument_id: str = Field(min_length=1, max_length=40)
    action: Action
    quantity: int | None = Field(default=None, gt=0, le=10_000_000)
    rationale: str = Field(min_length=1, max_length=20000)
    evidence: list[dict[str, Any]] = Field(default_factory=list)
    confidence: Decimal | None = Field(default=None, ge=0, le=1)
    mode: Literal["paper"] = "paper"
    paper_account_id: uuid.UUID | None = None
    task_id: uuid.UUID | None = None

    @model_validator(mode="after")
    def _order_fields(self):
        if self.action in ORDER_ACTIONS:
            if self.quantity is None or self.paper_account_id is None:
                raise ValueError(f"{self.action} requires quantity and paper_account_id")
            if not self.evidence:
                raise ValueError(f"{self.action} requires at least one evidence item")
        elif self.quantity is not None:
            raise ValueError(f"{self.action} must not have quantity")
        return self


class DecisionReview(BaseModel):
    reviewer_id: str = Field(min_length=1, max_length=50)
    approve: bool
    note: str = Field(min_length=1, max_length=5000)


class DecisionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    employee_id: str
    instrument_id: str
    action: Action
    quantity: int | None
    rationale: str
    evidence: list[dict[str, Any]]
    confidence: Decimal | None
    mode: str
    paper_account_id: str | None
    status: str
    task_id: uuid.UUID | None
    context_snapshot: dict[str, Any]
    reviewer_id: str | None
    review_note: str | None
    reviewed_at: datetime | None
    execution: dict[str, Any]
    executed_at: datetime | None
    trace_id: str | None
    created_at: datetime
