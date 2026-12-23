"""inbound_events 테이블 모델: 다른 서비스(analytics 등)에서 받은 이벤트 수신함. event_id 기본키로 중복 수신을 제거한다(at-least-once 대응)."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, DateTime, ForeignKey, String, Uuid, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from frontier_core.storage.base import Base


class InboundEvent(Base):
    __tablename__ = "inbound_events"

    event_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    source_service: Mapped[str] = mapped_column(String(50))
    type: Mapped[str] = mapped_column(String(50), index=True)
    schema_version: Mapped[str] = mapped_column(String(10))
    instrument_id: Mapped[str | None] = mapped_column(String(40), index=True)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    available_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    synthetic: Mapped[bool] = mapped_column(Boolean, default=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    trace_id: Mapped[str | None] = mapped_column(String(64))
    # 처리 결과: task_created | ignored_synthetic | ignored_type | decision_updated | already_final | ignored_unknown_order
    disposition: Mapped[str] = mapped_column(String(30))
    task_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("tasks.id"))
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
