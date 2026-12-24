"""업무·일정 API 요청/응답 스키마와 허용 값."""

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

# API로 만들 수 있는 업무
TaskKind = Literal["analysis", "review", "research", "report", "directive", "decision"]
# 평가 결과에 따라 시스템이 만드는 업무 포함
AnyTaskKind = Literal["analysis", "review", "research", "report", "directive", "decision", "retrospective", "lesson_check", "meeting"]
TaskStatus = Literal["queued", "running", "succeeded", "failed", "cancelled"]
TaskOrigin = Literal["ceo", "schedule", "event", "employee"]


class DecisionTarget(BaseModel):
    """투자 판단 업무의 대상. 답변이 형식 검증을 통과하면 이 계좌의 판단 제안이 된다."""

    instrument_id: str = Field(pattern=r"^[A-Z]{4}:[A-Z0-9.-]{1,30}$")
    paper_account_id: uuid.UUID


class TaskCreate(BaseModel):
    employee_id: str = Field(min_length=1, max_length=50)
    kind: TaskKind = "directive"
    title: str = Field(min_length=1, max_length=200)
    instruction: str = Field(min_length=1, max_length=20000)
    priority: int = Field(default=5, ge=0, le=9)
    dedupe_key: str | None = Field(default=None, max_length=200)
    parent_id: uuid.UUID | None = None
    max_attempts: int = Field(default=3, ge=1, le=10)
    timeout_seconds: int = Field(default=120, ge=5, le=3600)
    token_limit: int = Field(default=20000, ge=100, le=1_000_000)
    decision: DecisionTarget | None = None

    @model_validator(mode="after")
    def _decision_target(self):
        if (self.kind == "decision") != (self.decision is not None):
            raise ValueError("decision target is required for kind=decision and only allowed there")
        return self


class TaskOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    employee_id: str
    kind: AnyTaskKind
    params: dict[str, Any]
    title: str
    instruction: str
    priority: int
    status: TaskStatus
    origin: TaskOrigin
    origin_ref: str | None
    parent_id: uuid.UUID | None
    depth: int
    dedupe_key: str | None
    attempts: int
    max_attempts: int
    run_after: datetime
    cancel_requested: bool
    token_limit: int
    tokens_used: int
    result: str | None
    result_meta: dict[str, Any]
    error: str | None
    trace_id: str | None
    run_mode: Literal["normal", "replay"]
    as_of: datetime | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None


class ScheduleOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    employee_id: str
    kind: TaskKind
    title: str
    instruction: str
    weekdays: list[int]
    local_time: str
    timezone: str
    priority: int
    calendar: str | None = None
    enabled: bool
    last_run_at: datetime | None
    next_run_at: datetime | None


class ScheduleUpdate(BaseModel):
    enabled: bool | None = None
    weekdays: list[int] | None = None
    # 휴장일을 건너뛸 거래소. null을 명시하면 해제한다
    calendar: Literal["XKRX", "XNYS"] | None = None
    local_time: str | None = Field(default=None, pattern=r"^([01]\d|2[0-3]):[0-5]\d$")

    @field_validator("weekdays")
    @classmethod
    def _weekdays_range(cls, value: list[int] | None) -> list[int] | None:
        if value is not None and (not value or any(d < 0 or d > 6 for d in value)):
            raise ValueError("weekdays must be a non-empty list of 0..6")
        return value
