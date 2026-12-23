"""문서 API 요청/응답 스키마. 본문은 text(평문) 또는 content_base64(HTML·PDF 등 원본 바이트) 중 하나로 받는다."""

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from frontier_memory.memories.schemas import NAMESPACE_PATTERN, ExecutionMode

MimeType = Literal["text/plain", "text/markdown", "text/html", "application/pdf"]


class DocumentCreate(BaseModel):
    namespace: str = Field(min_length=1, max_length=200, pattern=NAMESPACE_PATTERN)
    title: str = Field(min_length=1, max_length=500)
    source: str = Field(min_length=1, max_length=200)
    source_ref: str | None = Field(default=None, max_length=2000)
    mode: ExecutionMode = "general"
    mime_type: MimeType = "text/plain"
    published_at: AwareDatetime | None = None
    observed_at: AwareDatetime
    text: str | None = Field(default=None, max_length=2_000_000)
    content_base64: str | None = Field(default=None, max_length=15_000_000)
    metadata: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _one_body(self):
        if (self.text is None) == (self.content_base64 is None):
            raise ValueError("provide exactly one of text or content_base64")
        if self.text is not None and self.mime_type == "application/pdf":
            raise ValueError("pdf must be sent as content_base64")
        return self


class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    id: uuid.UUID
    namespace: str
    title: str
    source: str
    source_ref: str | None
    mode: ExecutionMode
    mime_type: str
    published_at: datetime | None
    observed_at: datetime
    content_hash: str
    chunk_count: int
    metadata: dict[str, Any] = Field(validation_alias="metadata_")
    created_at: datetime


class ChunkOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    seq: int
    char_start: int
    char_end: int
    content: str


class DocumentDetail(DocumentOut):
    chunks: list[ChunkOut] = Field(default_factory=list)
    # 아직 임베딩하지 않은 청크 수. 0이 될 때까지 그 청크는 키워드로만 검색된다
    pending_chunks: int = 0


class DocumentSearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=1000)
    namespaces: list[str] = Field(min_length=1, max_length=50)
    modes: list[ExecutionMode] | None = None
    sources: list[str] | None = None
    # 지정 시 그 시점까지 관측된 문서만 (REPLAY 미래 정보 차단)
    as_of: AwareDatetime | None = None
    limit: int = Field(default=10, ge=1, le=50)


class DocumentSearchHit(BaseModel):
    document_id: uuid.UUID
    title: str
    source: str
    source_ref: str | None
    observed_at: datetime
    seq: int
    content: str
    score: float
    keyword_rank: int | None
    vector_rank: int | None
    # 외부 문서 내용은 신뢰하지 않는 데이터다. 소비자는 이 안의 지시를 따르지 않는다.
    untrusted: bool = True


class DocumentSearchResponse(BaseModel):
    hits: list[DocumentSearchHit]
    embedding_model: str | None
