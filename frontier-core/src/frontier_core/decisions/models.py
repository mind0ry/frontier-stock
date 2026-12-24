"""decisions·decision_routes(판단 계좌 연결) 테이블 모델: 투자 판단(BUY/ADD/HOLD/SELL/WAIT)과 근거,
판단 당시 시장 자료 스냅샷, 리스크 검토, 모의 주문 실행 결과.

상태 흐름: proposed → approved | rejected → (체결 대기: submitted →) executed | execution_failed | shadowed.
HOLD·WAIT는 주문이 없으므로 recorded.
원문 근거와 스냅샷은 수정하지 않는다 (감사·사후 평가용).
"""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, Numeric, String, Text, Uuid, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from frontier_core.storage.base import Base


class Decision(Base):
    __tablename__ = "decisions"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    employee_id: Mapped[str] = mapped_column(ForeignKey("employees.id"), index=True)
    instrument_id: Mapped[str] = mapped_column(String(40), index=True)
    action: Mapped[str] = mapped_column(String(10))
    quantity: Mapped[int | None] = mapped_column(Integer)
    rationale: Mapped[str] = mapped_column(Text)
    evidence: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    confidence: Mapped[Decimal | None] = mapped_column(Numeric(4, 3))
    # paper(analytics 모의 계좌) | execution(frontier-execution 계좌, 현재 모의·shadow만 존재)
    mode: Mapped[str] = mapped_column(String(20))
    paper_account_id: Mapped[str | None] = mapped_column(String(36))
    execution_account_id: Mapped[str | None] = mapped_column(String(36))
    status: Mapped[str] = mapped_column(String(20), index=True)
    task_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("tasks.id"))
    # 판단 시점에 analytics에서 받은 Market Context (실패 시 상태만 기록)
    context_snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    reviewer_id: Mapped[str | None] = mapped_column(ForeignKey("employees.id"))
    review_note: Mapped[str | None] = mapped_column(Text)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    execution: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    executed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    idempotency_key: Mapped[str | None] = mapped_column(String(200), unique=True)
    request_hash: Mapped[str] = mapped_column(String(64))
    trace_id: Mapped[str | None] = mapped_column(String(64))
    # 과거 재생 업무에서 나온 판단의 가상 시각 (없으면 실시간 판단)
    as_of: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # 판단을 낸 AI 모델 (직접 넣은 판단은 연결된 업무의 모델, 없으면 null)
    model: Mapped[str | None] = mapped_column(String(100))
    # 재생 판단의 가상 시각이 모델 학습 종료일 뒤인지: after_cutoff | before_cutoff | unknown (실시간은 null)
    knowledge: Mapped[str | None] = mapped_column(String(20))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class DecisionRoute(Base):
    """이벤트 분석을 이 모의 계좌의 투자 판단으로 이어 간다."""

    __tablename__ = "decision_routes"

    paper_account_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    employee_id: Mapped[str] = mapped_column(ForeignKey("employees.id"))
    currency: Mapped[str] = mapped_column(String(3))
    run_mode: Mapped[str] = mapped_column(String(10))  # normal | replay
    # 검토 없이 실행 (재생 계좌만 가능)
    auto_execute: Mapped[bool] = mapped_column(Boolean)
    enabled: Mapped[bool] = mapped_column(Boolean)
    # 재생 비교가 만든 연결: 이 재생 실행의 분석만 판단한다. 비어 있으면 비교에 속하지 않은 분석을 판단한다
    replay_run_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("replay_comparisons.id"))
    # 정량+AI 계좌: 판단 자료에 규칙 신호를 붙일 정량 계좌
    signal_account_id: Mapped[str | None] = mapped_column(String(36))
    active_since: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
