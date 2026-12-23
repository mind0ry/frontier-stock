"""API 요청/응답 Pydantic 스키마와 허용 값(종류·상태·실행 모드) 정의."""

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

MemoryKind = Literal["episodic", "semantic", "procedural"]
MemoryStatus = Literal["candidate", "verified", "rejected", "superseded"]
# 기억이 만들어진 실행 맥락. general = 특정 투자 모드와 무관한 지식, dev = 개발 더미.
ExecutionMode = Literal["replay", "paper", "broker_mock", "shadow", "live", "general", "dev"]

NAMESPACE_PATTERN = r"^[a-z0-9][a-z0-9_.:/-]*$"


class MemoryCandidateCreate(BaseModel):
    namespace: str = Field(min_length=1, max_length=200, pattern=NAMESPACE_PATTERN)
    kind: MemoryKind
    content: str = Field(min_length=1, max_length=20000)
    mode: ExecutionMode
    source: str = Field(min_length=1, max_length=200)
    source_ref: str | None = Field(default=None, max_length=2000)
    observed_at: AwareDatetime
    valid_from: AwareDatetime | None = None
    valid_until: AwareDatetime | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _validity_range(self):
        if self.valid_from and self.valid_until and self.valid_until <= self.valid_from:
            raise ValueError("valid_until must be after valid_from")
        return self


class MemoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    id: uuid.UUID
    namespace: str
    kind: MemoryKind
    content: str
    status: MemoryStatus
    mode: ExecutionMode
    source: str
    source_ref: str | None
    observed_at: datetime
    valid_from: datetime | None
    valid_until: datetime | None
    metadata: dict[str, Any] = Field(validation_alias="metadata_")
    embedding_model: str | None
    created_at: datetime
    updated_at: datetime


class StatusChangeRequest(BaseModel):
    status: Literal["verified", "rejected", "superseded"]
    actor: str = Field(min_length=1, max_length=200)
    reason: str = Field(min_length=1, max_length=2000)
    evidence: list[dict[str, Any]] = Field(default_factory=list)

    @model_validator(mode="after")
    def _verified_needs_evidence(self):
        if self.status == "verified" and not self.evidence:
            raise ValueError("verified requires at least one evidence item")
        return self


class SearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=1000)
    namespaces: list[str] = Field(min_length=1, max_length=50)
    statuses: list[MemoryStatus] = Field(default_factory=lambda: ["verified"], min_length=1)
    kinds: list[MemoryKind] | None = None
    modes: list[ExecutionMode] | None = None
    sources: list[str] | None = None
    # 지정 시 해당 시점에 관측·유효했던 기억만 반환 (REPLAY 미래 정보 차단용).
    as_of: AwareDatetime | None = None
    # true면 as_of 당시에 등록돼 있던 기억을 그때의 상태로 검색한다. 나중에 등록·검증된 기억은 빠지고, 나중에 대체된 기억은 나온다.
    point_in_time: bool = False
    limit: int = Field(default=10, ge=1, le=50)

    @model_validator(mode="after")
    def _point_in_time_needs_as_of(self):
        if self.point_in_time and self.as_of is None:
            raise ValueError("point_in_time requires as_of")
        return self


class SearchHit(BaseModel):
    memory: MemoryOut
    score: float
    keyword_rank: int | None
    vector_rank: int | None


class SearchResponse(BaseModel):
    hits: list[SearchHit]
    embedding_model: str | None
