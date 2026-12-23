"""pattern_studies 테이블 모델: 연구 한 번의 입력, 자료 범위, 조건별 결과."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, DateTime, String, Uuid, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from frontier_analytics.storage.base import Base


class PatternStudy(Base):
    __tablename__ = "pattern_studies"

    # 작업 id와 같다 (같은 작업을 다시 실행해도 한 번만 저장)
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    data_source: Mapped[str] = mapped_column(String(50))
    synthetic: Mapped[bool] = mapped_column(Boolean)
    params: Mapped[dict[str, Any]] = mapped_column(JSONB)
    # 자료 범위, 나눈 날짜, 비용, 시험한 조건 수
    summary: Mapped[dict[str, Any]] = mapped_column(JSONB)
    results: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
