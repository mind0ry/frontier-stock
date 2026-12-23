"""execution 테이블 모델: 계좌·보유, 위험 정책, 주문 의도, 체결, 긴급 정지, 감사 기록. sim_*는 시뮬레이션 증권사의 자체 기록이다."""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import BigInteger, Boolean, DateTime, ForeignKey, Identity, Integer, Numeric, String, Text, Uuid, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from frontier_execution.storage.base import Base

MONEY = Numeric(20, 6)
UTC = DateTime(timezone=True)


class Account(Base):
    __tablename__ = "accounts"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(100), unique=True)
    # broker_mock(시뮬레이션 증권사로 전송) | shadow(검증·기록만 하고 전송하지 않음)
    mode: Mapped[str] = mapped_column(String(20))
    currency: Mapped[str] = mapped_column(String(3))
    initial_cash: Mapped[Decimal] = mapped_column(MONEY)
    cash: Mapped[Decimal] = mapped_column(MONEY)
    allow_synthetic: Mapped[bool] = mapped_column(Boolean, default=False)
    # 값이 있으면 매수를 막는다 (증권사와 장부 불일치 등)
    blocked_reason: Mapped[str | None] = mapped_column(Text)
    reconciled_at: Mapped[datetime | None] = mapped_column(UTC)
    created_at: Mapped[datetime] = mapped_column(UTC, server_default=func.now())


class Position(Base):
    __tablename__ = "positions"

    account_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("accounts.id"), primary_key=True)
    instrument_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    quantity: Mapped[int] = mapped_column(BigInteger)
    avg_price: Mapped[Decimal] = mapped_column(MONEY)


class RiskPolicy(Base):
    """CEO가 승인한 한도. 고치지 않고 새 버전을 쌓으며 통화별 최신 버전이 유효하다."""

    __tablename__ = "risk_policies"

    version: Mapped[int] = mapped_column(Integer, Identity(), primary_key=True)
    currency: Mapped[str] = mapped_column(String(3), index=True)
    max_order_amount: Mapped[Decimal] = mapped_column(MONEY)
    max_position_amount: Mapped[Decimal] = mapped_column(MONEY)
    max_daily_loss: Mapped[Decimal] = mapped_column(MONEY)
    max_daily_buy_orders: Mapped[int] = mapped_column(Integer)
    max_quote_age_days: Mapped[int] = mapped_column(Integer)
    require_market_hours: Mapped[bool] = mapped_column(Boolean, default=True)
    # 선택 한도. 비어 있으면 적용하지 않는다: 1회 매수 수량 / 20일 평균 거래량, 시작 금액 대비 총손실(평가손실 포함)
    max_volume_ratio: Mapped[Decimal | None] = mapped_column(Numeric(7, 6))
    max_total_loss: Mapped[Decimal | None] = mapped_column(MONEY)
    approved_by: Mapped[str] = mapped_column(String(50))
    note: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(UTC, server_default=func.now())


class OrderIntent(Base):
    """주문 의도와 그 진행 상태.

    accepted → submitting → submitted → partially_filled → filled | cancelled | broker_rejected
    검증 실패는 rejected, shadow 계좌는 shadowed, 전송됐는지 확인되지 않은 채 증권사에 없으면 not_at_broker로 끝난다.
    """

    __tablename__ = "order_intents"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    idempotency_key: Mapped[str] = mapped_column(String(200), unique=True)
    request_hash: Mapped[str] = mapped_column(String(64))
    account_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("accounts.id"), index=True)
    instrument_id: Mapped[str] = mapped_column(String(40))
    side: Mapped[str] = mapped_column(String(4))
    quantity: Mapped[int] = mapped_column(BigInteger)
    limit_price: Mapped[Decimal | None] = mapped_column(MONEY)
    policy_version: Mapped[int] = mapped_column(Integer)
    strategy_version: Mapped[str] = mapped_column(String(100))
    client_ref: Mapped[str | None] = mapped_column(String(200))
    trace_id: Mapped[str | None] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(20), index=True)
    # 거절 사유 목록 [{"code", "message"}]과 검증에 쓴 시세
    violations: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    quote: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    # 현금·보유 한도 계산에 쓴 주당 가격 (미체결 주문이 묶어 두는 금액)
    reserve_price: Mapped[Decimal | None] = mapped_column(MONEY)
    avg_fill_price: Mapped[Decimal | None] = mapped_column(MONEY)
    filled_quantity: Mapped[int] = mapped_column(BigInteger, default=0)
    cancel_requested: Mapped[bool] = mapped_column(Boolean, default=False)
    error: Mapped[str | None] = mapped_column(Text)
    submitted_at: Mapped[datetime | None] = mapped_column(UTC)
    finished_at: Mapped[datetime | None] = mapped_column(UTC)
    created_at: Mapped[datetime] = mapped_column(UTC, server_default=func.now())


class Fill(Base):
    __tablename__ = "fills"

    # 증권사가 준 체결 번호. 같은 체결을 두 번 반영하지 않는 기준이다
    broker_fill_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    intent_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("order_intents.id"), index=True)
    quantity: Mapped[int] = mapped_column(BigInteger)
    price: Mapped[Decimal] = mapped_column(MONEY)
    fee: Mapped[Decimal] = mapped_column(MONEY)
    tax: Mapped[Decimal] = mapped_column(MONEY)
    realized_pnl: Mapped[Decimal] = mapped_column(MONEY, default=0)
    filled_at: Mapped[datetime] = mapped_column(UTC)


class KillSwitch(Base):
    """긴급 정지. 행은 항상 하나(id=1)다."""

    __tablename__ = "kill_switch"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    engaged: Mapped[bool] = mapped_column(Boolean)
    actor: Mapped[str] = mapped_column(String(50))
    reason: Mapped[str] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(UTC, server_default=func.now(), onupdate=func.now())


class AuditLog(Base):
    """추가만 하는 감사 기록. DB 트리거가 수정·삭제를 막는다."""

    __tablename__ = "audit_log"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    event: Mapped[str] = mapped_column(String(50))
    actor: Mapped[str] = mapped_column(String(50))
    subject: Mapped[str | None] = mapped_column(String(100), index=True)
    detail: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(UTC, server_default=func.now())


class EventOutbox(Base):
    """core로 보낼 이벤트 대기열. status는 pending | sent | failed."""

    __tablename__ = "event_outbox"

    event_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(String(20))
    attempts: Mapped[int] = mapped_column(Integer)
    next_attempt_at: Mapped[datetime] = mapped_column(UTC, server_default=func.now())
    sent_at: Mapped[datetime | None] = mapped_column(UTC)
    last_error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(UTC, server_default=func.now())


class SimAccount(Base):
    __tablename__ = "sim_accounts"

    account_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    initial_cash: Mapped[Decimal] = mapped_column(MONEY)


class SimOrder(Base):
    __tablename__ = "sim_orders"

    client_order_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    account_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    instrument_id: Mapped[str] = mapped_column(String(40))
    side: Mapped[str] = mapped_column(String(4))
    quantity: Mapped[int] = mapped_column(BigInteger)
    # open | filled | cancelled | expired(당일 주문의 남은 수량 만료)
    status: Mapped[str] = mapped_column(String(20))
    limit_price: Mapped[Decimal | None] = mapped_column(MONEY)
    market_price: Mapped[Decimal] = mapped_column(MONEY)
    created_at: Mapped[datetime] = mapped_column(UTC, server_default=func.now())


class SimFill(Base):
    __tablename__ = "sim_fills"

    id: Mapped[str] = mapped_column(String(100), primary_key=True)
    client_order_id: Mapped[str] = mapped_column(ForeignKey("sim_orders.client_order_id"), index=True)
    quantity: Mapped[int] = mapped_column(BigInteger)
    price: Mapped[Decimal] = mapped_column(MONEY)
    fee: Mapped[Decimal] = mapped_column(MONEY)
    tax: Mapped[Decimal] = mapped_column(MONEY)
    filled_at: Mapped[datetime] = mapped_column(UTC)
