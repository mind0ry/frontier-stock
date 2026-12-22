"""모의투자 테이블 모델: paper_accounts(가상 계좌·현금·연결 전략), paper_positions(보유 수량·평균단가), paper_orders(가상 주문·체결 기록, 멱등 키)."""

import uuid
from datetime import date, datetime
from decimal import Decimal

from typing import Any

from sqlalchemy import BigInteger, Boolean, Date, DateTime, ForeignKey, Numeric, String, Text, Uuid, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from frontier_analytics.storage.base import Base

MONEY = Numeric(20, 6)


class PaperAccount(Base):
    __tablename__ = "paper_accounts"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(100), unique=True)
    currency: Mapped[str] = mapped_column(String(3))
    initial_cash: Mapped[Decimal] = mapped_column(MONEY)
    cash: Mapped[Decimal] = mapped_column(MONEY)
    # 합성(가짜) 가격으로 체결 허용 여부 — 개발용 계좌만 true
    allow_synthetic: Mapped[bool] = mapped_column(Boolean, default=False)
    # 계좌 용도 설명 (예: 전략 sma_cross v1, AI 단독 비교군)
    purpose: Mapped[str | None] = mapped_column(Text)
    # 연결 전략 (없으면 수동 주문 계좌). 전략 계좌는 run-strategy로 목표 비중에 맞춰 가상 주문한다.
    strategy: Mapped[str | None] = mapped_column(String(50))
    strategy_params: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    instrument_ids: Mapped[list[str]] = mapped_column(JSONB, default=list)
    # 전략 신호에 쓸 일봉 출처 (없으면 합성 제외 전체)
    data_source: Mapped[str | None] = mapped_column(String(50))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class PaperPosition(Base):
    __tablename__ = "paper_positions"

    account_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("paper_accounts.id"), primary_key=True)
    instrument_id: Mapped[str] = mapped_column(ForeignKey("instruments.instrument_id"), primary_key=True)
    quantity: Mapped[int] = mapped_column(BigInteger)
    avg_price: Mapped[Decimal] = mapped_column(MONEY)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class PaperOrder(Base):
    __tablename__ = "paper_orders"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    account_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("paper_accounts.id"), index=True)
    instrument_id: Mapped[str] = mapped_column(String(40))
    side: Mapped[str] = mapped_column(String(4))  # buy | sell
    quantity: Mapped[int] = mapped_column(BigInteger)
    # filled | rejected
    status: Mapped[str] = mapped_column(String(20))
    fill_price: Mapped[Decimal | None] = mapped_column(MONEY)
    fee: Mapped[Decimal] = mapped_column(MONEY, default=0)
    tax: Mapped[Decimal] = mapped_column(MONEY, default=0)
    # 체결 기준가로 쓴 일봉 날짜·출처
    price_date: Mapped[date | None] = mapped_column(Date)
    price_source: Mapped[str | None] = mapped_column(String(50))
    reject_reason: Mapped[str | None] = mapped_column(Text)
    idempotency_key: Mapped[str | None] = mapped_column(String(200), unique=True)
    request_hash: Mapped[str] = mapped_column(String(64))
    # 주문을 낸 주체의 참조 (예: core 투자 판단 id)
    client_ref: Mapped[str | None] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
