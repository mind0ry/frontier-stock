"""투자 판단 API 스키마와 규칙(주문이 필요한 행동은 수량·모의 계좌 필수, 모드별 계좌 지정)."""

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
    # paper: analytics 모의 계좌, execution: frontier-execution 계좌 (실전 계좌는 없다)
    mode: Literal["paper", "execution"] = "paper"
    paper_account_id: uuid.UUID | None = None
    execution_account_id: uuid.UUID | None = None
    task_id: uuid.UUID | None = None

    @model_validator(mode="after")
    def _order_fields(self):
        wanted, other = ("paper_account_id", "execution_account_id") if self.mode == "paper" else (
            "execution_account_id", "paper_account_id")
        if getattr(self, other) is not None:
            raise ValueError(f"{other} is not allowed in {self.mode} mode")
        if self.action in ORDER_ACTIONS:
            if self.quantity is None or getattr(self, wanted) is None:
                raise ValueError(f"{self.action} requires quantity and {wanted}")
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
    execution_account_id: str | None
    status: str
    task_id: uuid.UUID | None
    context_snapshot: dict[str, Any]
    reviewer_id: str | None
    review_note: str | None
    reviewed_at: datetime | None
    execution: dict[str, Any]
    executed_at: datetime | None
    trace_id: str | None
    # 과거 재생 판단의 가상 시각 (실시간 판단은 null)
    as_of: datetime | None
    model: str | None
    # 재생 판단만: after_cutoff가 아니면 모델이 결과를 알고 있었을 수 있어 참고용이다
    knowledge: Literal["after_cutoff", "before_cutoff", "unknown"] | None
    created_at: datetime


class RouteIn(BaseModel):
    employee_id: str = Field(default="cio", min_length=1, max_length=50)
    enabled: bool = True
    # 재생 계좌에서만 true로 할 수 있다
    auto_execute: bool = False


class RouteOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    paper_account_id: str
    employee_id: str
    currency: str
    run_mode: Literal["normal", "replay"]
    auto_execute: bool
    enabled: bool
    # 재생 비교가 관리하는 연결이면 그 비교의 ID
    replay_run_id: uuid.UUID | None
    signal_account_id: str | None
    active_since: datetime
