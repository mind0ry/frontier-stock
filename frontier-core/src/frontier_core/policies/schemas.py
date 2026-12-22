"""정책 API 스키마: 초안 생성, CEO 활성화, 응답."""

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class PolicyCreate(BaseModel):
    key: str = Field(min_length=1, max_length=100, pattern=r"^[a-z0-9_.]+$")
    value: dict[str, Any]
    description: str = Field(min_length=1, max_length=2000)
    created_by: str = Field(default="ceo", min_length=1, max_length=50)


class PolicyActivate(BaseModel):
    # CEO만 활성화할 수 있다
    actor: str = Field(min_length=1, max_length=50)
    note: str = Field(min_length=1, max_length=2000)


class PolicyOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    key: str
    version: int
    value: dict[str, Any]
    status: str
    description: str
    created_by: str
    approved_by: str | None
    approval_note: str | None
    approved_at: datetime | None
    created_at: datetime
