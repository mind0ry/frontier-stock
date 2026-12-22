"""replay_runs 테이블 모델: 과거 구간 재생 실행 1회의 범위(종목·기간·출처), 상태, 재생 이벤트 수, 타임라인 요약(최대 500건)."""

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import Date, DateTime, Integer, String, Uuid, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from frontier_analytics.storage.base import Base


class ReplayRun(Base):
    __tablename__ = "replay_runs"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    instrument_ids: Mapped[list[str]] = mapped_column(JSONB, default=list)
    start: Mapped[date] = mapped_column(Date)
    end: Mapped[date] = mapped_column(Date)
    data_source: Mapped[str] = mapped_column(String(50))
    # planned(발행 안 함) | published(outbox에 재생 메시지 기록)
    status: Mapped[str] = mapped_column(String(20))
    events_total: Mapped[int] = mapped_column(Integer, default=0)
    timeline: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
