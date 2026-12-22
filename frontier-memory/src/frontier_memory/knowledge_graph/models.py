"""지식 그래프 테이블 모델: kg_nodes(기업·산업·제품 등 개체), kg_edges(관계: 출처·유효기간·확인/추론 상태·신뢰도·근거).

MASTER_PROMPT §6 Financial Knowledge Graph: 추론 관계와 확인된 관계를 구분하고 출처·유효기간을 함께 저장한다.
"""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import DateTime, ForeignKey, Numeric, String, Text, UniqueConstraint, Uuid, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from frontier_memory.memories.models import Base


class KgNode(Base):
    __tablename__ = "kg_nodes"
    __table_args__ = (UniqueConstraint("namespace", "node_type", "name", name="uq_kg_nodes_identity"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    namespace: Mapped[str] = mapped_column(String(200), index=True)
    node_type: Mapped[str] = mapped_column(String(30))
    name: Mapped[str] = mapped_column(String(300))
    aliases: Mapped[list[str]] = mapped_column(JSONB, default=list)
    # 외부 식별자 등 (예: {"instrument_id": "XKRX:005930"})
    attributes: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    source: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class KgEdge(Base):
    __tablename__ = "kg_edges"
    __table_args__ = (
        UniqueConstraint("src_id", "dst_id", "relation", "source", name="uq_kg_edges_identity"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    namespace: Mapped[str] = mapped_column(String(200), index=True)
    src_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("kg_nodes.id"), index=True)
    dst_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("kg_nodes.id"), index=True)
    relation: Mapped[str] = mapped_column(String(30))
    # confirmed(출처로 확인) | inferred(추론, 검증 전)
    status: Mapped[str] = mapped_column(String(20))
    confidence: Mapped[Decimal | None] = mapped_column(Numeric(4, 3))
    source: Mapped[str] = mapped_column(String(200))
    source_ref: Mapped[str | None] = mapped_column(Text)
    valid_from: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    valid_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    evidence: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
