"""회의 API 스키마: 요청(주제·참여 직원 2~5명·최대 3라운드·토큰 예산)과 응답(발언 포함)."""

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class MeetingCreate(BaseModel):
    topic: str = Field(min_length=1, max_length=5000)
    participants: list[str] = Field(min_length=2, max_length=5)
    max_rounds: int = Field(default=2, ge=1, le=3)
    token_limit: int = Field(default=60000, ge=500, le=500_000)
    # True면 업무 큐에 넣고 바로 응답한다(202). 진행 상태는 단건 조회로 확인한다
    background: bool = False


class MeetingMessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    round: int
    seq: int
    employee_id: str
    content: str
    provider: str
    model: str
    usage: dict[str, Any]


class MeetingOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    topic: str
    participants: list[str]
    max_rounds: int
    token_limit: int
    tokens_used: int
    status: str
    summary: str | None
    error: str | None
    task_id: uuid.UUID | None = None
    # 회의 시작 때 모아 모두에게 준 참고 자료. 외부 글이 섞여 있다
    context: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime
    finished_at: datetime | None
    messages: list[MeetingMessageOut] = Field(default_factory=list)
