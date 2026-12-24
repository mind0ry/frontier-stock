"""memory_outbox·lessons(복기 교훈)·lesson_checks(교훈 재확인) 테이블 모델. memory_outbox: memory로 보낼 기억 후보(업무 결과 등).
업무 완료와 같은 트랜잭션에 저장하고 worker가 전달한다(memory 장애 대비)."""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import BigInteger, Boolean, DateTime, Float, ForeignKey, Integer, Numeric, String, Text, Uuid, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from frontier_core.storage.base import Base


class MemoryOutbox(Base):
    __tablename__ = "memory_outbox"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    task_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("tasks.id"), index=True)
    # memory POST /api/v1/memories/candidates 요청 본문
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB)
    idempotency_key: Mapped[str] = mapped_column(String(200), unique=True)
    # pending | sent | failed
    status: Mapped[str] = mapped_column(String(20), index=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    next_attempt_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    last_error: Mapped[str | None] = mapped_column(Text)
    memory_id: Mapped[str | None] = mapped_column(String(36))
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Lesson(Base):
    """복기에서 나온 교훈. 다른 기간의 사례로 재확인(confirmed)된 것만 memory 후보로 보낸다."""

    __tablename__ = "lessons"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    decision_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("decisions.id"), index=True)
    task_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tasks.id"))
    employee_id: Mapped[str] = mapped_column(ForeignKey("employees.id"))
    rule: Mapped[str] = mapped_column(Text)
    applies_when: Mapped[str] = mapped_column(Text)
    # 교훈이 말하는 예측 기간(일). 재확인도 같은 기간의 결과로 한다
    horizon_days: Mapped[int] = mapped_column(Integer)
    run_mode: Mapped[str] = mapped_column(String(10))
    provider: Mapped[str] = mapped_column(String(50))
    synthetic: Mapped[bool] = mapped_column(Boolean)
    # 교훈을 배울 때 공개된 자료의 끝. 이 시각 이후의 판단만 재확인에 쓴다
    learned_until: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # testing | confirmed | refuted | inconclusive
    status: Mapped[str] = mapped_column(String(20), index=True)
    examined: Mapped[int] = mapped_column(Integer, default=0)
    applied: Mapped[int] = mapped_column(Integer, default=0)
    hits: Mapped[int] = mapped_column(Integer, default=0)
    # 우연히 이만큼 맞을 확률 (판정할 때만 채운다)
    chance_probability: Mapped[float | None] = mapped_column(Float)
    concluded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class LessonCheck(Base):
    """교훈을 사례 하나에 적용해 본 결과."""

    __tablename__ = "lesson_checks"

    lesson_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("lessons.id"), primary_key=True)
    decision_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("decisions.id"), primary_key=True)
    task_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tasks.id"))
    # up | down | none(교훈이 해당하지 않음)
    direction: Mapped[str] = mapped_column(String(4))
    # 시장 기준 ETF 대비 수익률 (기준이 없으면 종목 수익률)
    outcome_return: Mapped[Decimal] = mapped_column(Numeric(12, 6))
    hit: Mapped[bool | None] = mapped_column(Boolean)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
