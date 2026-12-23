"""replay_comparisons 테이블 모델: 지수·정량·AI·정량+AI 계좌를 같은 과거 구간에서 비교하는 실행 1회의 요청, 진행 위치, 결과.

상태 흐름: preparing → running → finishing → succeeded. 도중에 failed(다시 해도 안 되는 오류)나 cancelled가 될 수 있다.
ID는 analytics의 replay_run_id와 같다.
"""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, Integer, String, Text, Uuid, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from frontier_core.storage.base import Base

ACTIVE = ("preparing", "running", "finishing")


class ReplayComparison(Base):
    __tablename__ = "replay_comparisons"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    request: Mapped[dict[str, Any]] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(String(20), index=True)
    # 역할(index·quant·ai·quant_ai) → 모의 계좌 ID
    accounts: Mapped[dict[str, str | None]] = mapped_column(JSONB, default=dict)
    # 준비할 때 고정한 재생 이벤트 (market-event v1)와 다음에 처리할 위치
    events: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    next_event: Mapped[int] = mapped_column(Integer, default=0)
    start_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    end_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    warnings: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    result: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    error: Mapped[str | None] = mapped_column(Text)
    idempotency_key: Mapped[str | None] = mapped_column(String(200), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    @property
    def events_total(self) -> int:
        return len(self.events)
