"""이벤트·outbox 테이블 모델: market_events(감지된 시장 이벤트, 같은 유형·종목·날짜·출처·구분 키는 1건),
outbox_messages(core로 보낼 메시지, 재시도 상태).

outbox 패턴: 이벤트와 outbox 행을 같은 트랜잭션에 저장하고, 별도 publisher가 전달한다. core 장애가 수집을 막지 않는다.
"""

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import BigInteger, Boolean, Date, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint, Uuid, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from frontier_analytics.storage.base import Base


class MarketEvent(Base):
    __tablename__ = "market_events"
    __table_args__ = (
        UniqueConstraint("type", "instrument_id", "trade_date", "data_source", "dedupe_key", name="uq_market_events_key"),
    )

    event_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    type: Mapped[str] = mapped_column(String(50), index=True)
    instrument_id: Mapped[str] = mapped_column(ForeignKey("instruments.instrument_id"), index=True)
    trade_date: Mapped[date] = mapped_column(Date)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    available_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    data_source: Mapped[str] = mapped_column(String(50))
    synthetic: Mapped[bool] = mapped_column(Boolean, default=False)
    # 일봉 이벤트는 빈 값, 뉴스·공시는 글 id
    dedupe_key: Mapped[str] = mapped_column(String(100), default="", server_default="")
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    trace_id: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class OutboxMessage(Base):
    __tablename__ = "outbox_messages"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    event_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("market_events.event_id"), index=True)
    destination: Mapped[str] = mapped_column(String(50))
    # replay 메시지면 실행 ID와 보낼 본문(재생용 event_id·mode·as_of 포함)을 직접 담는다. 일반 메시지는 None.
    replay_run_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, index=True)
    payload: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    # pending | sent | failed(영구 실패: 4xx 또는 최대 시도 초과)
    status: Mapped[str] = mapped_column(String(20), index=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    next_attempt_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    last_error: Mapped[str | None] = mapped_column(Text)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
