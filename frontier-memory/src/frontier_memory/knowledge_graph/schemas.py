"""지식 그래프 API 스키마와 허용 값(노드 유형, 관계 유형, 관계 상태). confirmed 관계는 근거 1건 이상 필수."""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from frontier_memory.memories.schemas import NAMESPACE_PATTERN

NodeType = Literal["company", "industry", "product", "commodity", "policy", "person", "other"]
Relation = Literal["supplies", "customer_of", "competitor_of", "belongs_to", "produces", "affected_by", "related_to"]
EdgeStatus = Literal["confirmed", "inferred"]


class NodeUpsert(BaseModel):
    namespace: str = Field(min_length=1, max_length=200, pattern=NAMESPACE_PATTERN)
    node_type: NodeType
    name: str = Field(min_length=1, max_length=300)
    aliases: list[str] = Field(default_factory=list, max_length=50)
    attributes: dict[str, Any] = Field(default_factory=dict)
    source: str = Field(min_length=1, max_length=200)


class NodeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    namespace: str
    node_type: NodeType
    name: str
    aliases: list[str]
    attributes: dict[str, Any]
    source: str
    created_at: datetime


class EdgeCreate(BaseModel):
    src_id: uuid.UUID
    dst_id: uuid.UUID
    relation: Relation
    status: EdgeStatus = "inferred"
    confidence: Decimal | None = Field(default=None, ge=0, le=1)
    source: str = Field(min_length=1, max_length=200)
    source_ref: str | None = Field(default=None, max_length=2000)
    valid_from: AwareDatetime | None = None
    valid_until: AwareDatetime | None = None
    evidence: list[dict[str, Any]] = Field(default_factory=list)

    @model_validator(mode="after")
    def _rules(self):
        if self.src_id == self.dst_id:
            raise ValueError("self-loop edges are not allowed")
        if self.valid_from and self.valid_until and self.valid_until <= self.valid_from:
            raise ValueError("valid_until must be after valid_from")
        if self.status == "confirmed" and not self.evidence:
            raise ValueError("confirmed edges require at least one evidence item")
        return self


class EdgeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    namespace: str
    src_id: uuid.UUID
    dst_id: uuid.UUID
    relation: Relation
    status: EdgeStatus
    confidence: Decimal | None
    source: str
    source_ref: str | None
    valid_from: datetime | None
    valid_until: datetime | None
    evidence: list[dict[str, Any]]
    created_at: datetime


class MentionsRequest(BaseModel):
    """본문에 이름·별칭·종목 ID(attributes.instrument_id)가 나오는 개체와 그 관계를 찾는다."""

    text: str = Field(min_length=1, max_length=20000)
    namespaces: list[str] = Field(min_length=1, max_length=50)
    # 지정하면 그 시점에 유효했다고 알려진 관계만 (유효 시작을 모르는 관계는 제외)
    as_of: AwareDatetime | None = None
    limit: int = Field(default=20, ge=1, le=100)


class MentionsOut(BaseModel):
    mentioned: list[uuid.UUID]
    nodes: list[NodeOut]
    edges: list[EdgeOut]


class NeighborsOut(BaseModel):
    center: uuid.UUID
    depth: int
    as_of: datetime | None
    nodes: list[NodeOut]
    edges: list[EdgeOut]
