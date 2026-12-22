"""backtest_runs 테이블 모델: 백테스트·워크포워드 1회의 입력(전략·버전·파라미터·기간·데이터 출처·비용)과 결과(지표·벤치마크·평가액 곡선·매매)."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import Boolean, Date, DateTime, Numeric, String, Text, Uuid, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from frontier_analytics.storage.base import Base


class BacktestRun(Base):
    __tablename__ = "backtest_runs"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    # single(단일 백테스트) | walk_forward(워크포워드 검증) | portfolio(다종목)
    kind: Mapped[str] = mapped_column(String(20), default="single")
    strategy: Mapped[str] = mapped_column(String(50), index=True)
    strategy_version: Mapped[str] = mapped_column(String(20))
    params: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    instrument_id: Mapped[str] = mapped_column(String(40), index=True)
    start: Mapped[date] = mapped_column(Date)
    end: Mapped[date] = mapped_column(Date)
    data_source: Mapped[str] = mapped_column(String(50))
    synthetic: Mapped[bool] = mapped_column(Boolean, default=False)
    initial_cash: Mapped[Decimal] = mapped_column(Numeric(20, 6))
    costs: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    # succeeded | failed
    status: Mapped[str] = mapped_column(String(20))
    metrics: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    benchmark_metrics: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    equity: Mapped[list[Any]] = mapped_column(JSONB, default=list)
    trades: Mapped[list[Any]] = mapped_column(JSONB, default=list)
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
