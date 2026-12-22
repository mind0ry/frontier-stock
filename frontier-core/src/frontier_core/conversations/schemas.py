"""대화 API 요청/응답 스키마."""

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

Channel = Literal["api", "telegram", "web"]


class ConversationCreate(BaseModel):
    employee_id: str = Field(min_length=1, max_length=50)
    title: str = Field(default="새 대화", min_length=1, max_length=200)
    channel: Channel = "api"


class ConversationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    employee_id: str
    title: str
    channel: Channel
    status: str
    last_seq: int
    created_at: datetime
    updated_at: datetime


class MessageCreate(BaseModel):
    content: str = Field(min_length=1, max_length=20000)


class MessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    conversation_id: uuid.UUID
    seq: int
    role: Literal["ceo", "employee", "system"]
    content: str
    reply_to_id: uuid.UUID | None
    provider: str | None
    model: str | None
    prompt_version: str | None
    usage: dict[str, Any]
    trace_id: str | None
    created_at: datetime


class ExchangeOut(BaseModel):
    """CEO 메시지 1건과 직원 응답 1건의 묶음."""

    ceo_message: MessageOut
    reply: MessageOut
