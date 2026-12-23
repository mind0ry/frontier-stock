"""업무 큐 테이블 모델: tasks(AI 직원 업무, 상태·우선순위·임대·재시도·비용 한도·재귀 깊이), schedules(정기 업무 정의).

임대(lease): worker가 업무를 가져가면 lease_expires_at까지 소유한다. 만료되면 다른 worker가 다시 가져갈 수 있다(장애 복구).
"""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text, Uuid, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from frontier_core.storage.base import Base


class Task(Base):
    __tablename__ = "tasks"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    employee_id: Mapped[str] = mapped_column(ForeignKey("employees.id"), index=True)
    kind: Mapped[str] = mapped_column(String(30))
    title: Mapped[str] = mapped_column(String(200))
    instruction: Mapped[str] = mapped_column(Text)
    # 클수록 먼저 처리 (0~9)
    priority: Mapped[int] = mapped_column(Integer, default=5)
    # queued | running | succeeded | failed | cancelled
    status: Mapped[str] = mapped_column(String(20), index=True)
    # ceo | schedule | event | employee
    origin: Mapped[str] = mapped_column(String(20))
    origin_ref: Mapped[str | None] = mapped_column(String(200))
    parent_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("tasks.id"))
    depth: Mapped[int] = mapped_column(Integer, default=0)
    # 같은 업무 중복 생성 방지 키 (예: event:<event_id>, schedule:<id>:<시각>)
    dedupe_key: Mapped[str | None] = mapped_column(String(200), unique=True)
    idempotency_key: Mapped[str | None] = mapped_column(String(200), unique=True)
    # 업무 종류별 매개변수 (decision: 종목·계좌, retrospective: 판단, lesson_check: 교훈·사례)
    params: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, default=3)
    run_after: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    timeout_seconds: Mapped[int] = mapped_column(Integer, default=120)
    lease_owner: Mapped[str | None] = mapped_column(String(100))
    lease_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancel_requested: Mapped[bool] = mapped_column(Boolean, default=False)
    # 비용 한도: AI 출력+입력 토큰 합계 상한 (None이면 기본값 적용)
    token_limit: Mapped[int] = mapped_column(Integer, default=20000)
    tokens_used: Mapped[int] = mapped_column(Integer, default=0)
    result: Mapped[str | None] = mapped_column(Text)
    result_meta: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    error: Mapped[str | None] = mapped_column(Text)
    trace_id: Mapped[str | None] = mapped_column(String(64))
    # normal | replay. replay 업무는 as_of(가상 시각) 이후 정보를 쓰지 않는다.
    run_mode: Mapped[str] = mapped_column(String(10), default="normal")
    as_of: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class Schedule(Base):
    """정기 업무 정의. 지정 요일·현지 시각마다 업무를 하나 만든다 (기본 비활성)."""

    __tablename__ = "schedules"

    id: Mapped[str] = mapped_column(String(50), primary_key=True)
    employee_id: Mapped[str] = mapped_column(ForeignKey("employees.id"))
    kind: Mapped[str] = mapped_column(String(30))
    title: Mapped[str] = mapped_column(String(200))
    instruction: Mapped[str] = mapped_column(Text)
    # 0=월 ... 6=일
    weekdays: Mapped[list[int]] = mapped_column(JSONB, default=list)
    local_time: Mapped[str] = mapped_column(String(5))  # "HH:MM"
    timezone: Mapped[str] = mapped_column(String(50), default="Asia/Seoul")
    priority: Mapped[int] = mapped_column(Integer, default=5)
    # XKRX | XNYS. 있으면 실행 시각에 analytics에 거래일인지 물어 휴장일은 건너뛴다
    calendar: Mapped[str | None] = mapped_column(String(10))
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    next_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
