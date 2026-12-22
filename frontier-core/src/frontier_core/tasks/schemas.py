"""업무·일정 API 요청/응답 스키마와 허용 값."""

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

TaskKind = Literal["analysis", "review", "research", "report", "directive"]
TaskStatus = Literal["queued", "running", "succeeded", "failed", "cancelled"]
TaskOrigin = Literal["ceo", "schedule", "event", "employee"]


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


class TaskOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    employee_id: str
    kind: TaskKind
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
    enabled: bool
    last_run_at: datetime | None
    next_run_at: datetime | None


class ScheduleUpdate(BaseModel):
    enabled: bool | None = None
    weekdays: list[int] | None = None
    local_time: str | None = Field(default=None, pattern=r"^([01]\d|2[0-3]):[0-5]\d$")

    @field_validator("weekdays")
    @classmethod
    def _weekdays_range(cls, value: list[int] | None) -> list[int] | None:
        if value is not None and (not value or any(d < 0 or d > 6 for d in value)):
            raise ValueError("weekdays must be a non-empty list of 0..6")
        return value
