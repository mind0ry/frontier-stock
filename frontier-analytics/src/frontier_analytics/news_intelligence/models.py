"""news_items(뉴스·공시 1건)·news_item_instruments(관련 종목) 테이블 모델. 같은 사건의 글은 case_id(첫 글의 id)가 같다."""

import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, String, Text, UniqueConstraint, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column

from frontier_analytics.storage.base import Base


class NewsItem(Base):
    __tablename__ = "news_items"
    __table_args__ = (UniqueConstraint("source", "external_id", name="uq_news_items_source_external"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    kind: Mapped[str] = mapped_column(String(20))  # disclosure | news
    source: Mapped[str] = mapped_column(String(50))
    external_id: Mapped[str] = mapped_column(String(1000))
    title: Mapped[str] = mapped_column(Text)
    url: Mapped[str] = mapped_column(Text)
    publisher: Mapped[str] = mapped_column(String(100))
    category: Mapped[str | None] = mapped_column(String(30))
    case_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    # 발표 '날짜'만 알 때 true (published_at은 그날 0시)
    date_only: Mapped[bool] = mapped_column(Boolean)
    available_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    synthetic: Mapped[bool] = mapped_column(Boolean)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class NewsItemInstrument(Base):
    __tablename__ = "news_item_instruments"

    item_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("news_items.id"), primary_key=True)
    instrument_id: Mapped[str] = mapped_column(ForeignKey("instruments.instrument_id"), primary_key=True, index=True)
