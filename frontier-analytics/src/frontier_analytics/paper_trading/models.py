"""모의투자 테이블 모델: paper_accounts(가상 계좌·현금·연결 전략), paper_positions(보유 수량·평균단가),
paper_orders(가상 주문·체결 기록, 멱등 키)."""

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
    # 비교 그룹: quant | ai | quant_ai | ai_memory | ai_team (없으면 비교 대상이 아님)
    comparison_group: Mapped[str | None] = mapped_column(String(20))
    # 출금 예정 금액: 매수에 쓰지 않는 현금. 현금이 모자라면 보유 종목을 팔아 마련한다 (paper_trading/reserve.py)
    reserved_cash: Mapped[Decimal] = mapped_column(MONEY, default=Decimal(0), server_default="0")
    reserve_note: Mapped[str | None] = mapped_column(String(200))
    # 지금까지의 출금 - 입금과 보정 배수. 평가액 × 배수는 "돈을 넣거나 빼지 않았다면"의 평가액이라 수익률이 입출금에 흔들리지 않는다
    withdrawn: Mapped[Decimal] = mapped_column(MONEY, default=Decimal(0), server_default="0")
    flow_factor: Mapped[Decimal] = mapped_column(Numeric(24, 12), default=Decimal(1), server_default="1")
    # 전략의 마지막 실행 기록 (전 종목 규칙 계좌: 고른 종목, 피한 종목과 이유). 설명용이며 계산에는 쓰지 않는다
    strategy_state: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    # 과거 재생 전용 계좌의 가상 현재 시각 (없으면 일반 모의 계좌)
    replay_clock: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class PaperCashFlow(Base):
    """모의 계좌에 넣거나 뺀 것으로 기록한 돈."""

    __tablename__ = "paper_cash_flows"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    account_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("paper_accounts.id"), index=True)
    # withdrawal(출금) | deposit(입금). amount는 항상 양수
    kind: Mapped[str] = mapped_column(String(10))
    amount: Mapped[Decimal] = mapped_column(MONEY)
    equity_before: Mapped[Decimal] = mapped_column(MONEY)
    note: Mapped[str | None] = mapped_column(String(200))
    idempotency_key: Mapped[str | None] = mapped_column(String(200), unique=True)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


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

    # 보유와 현금을 바꾼 주문의 상태
    EXECUTED = ("filled", "partially_filled")

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    account_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("paper_accounts.id"), index=True)
    instrument_id: Mapped[str] = mapped_column(String(40))
    side: Mapped[str] = mapped_column(String(4))  # buy | sell
    quantity: Mapped[int] = mapped_column(BigInteger)
    # 실제 체결 수량. 거래량 한도를 넘은 나머지는 취소된다
    filled_quantity: Mapped[int] = mapped_column(BigInteger, default=0)
    # pending(다음 장 시가 대기) | filled | partially_filled | rejected
    status: Mapped[str] = mapped_column(String(20))
    # last_close: 접수 즉시 최근 종가로 체결 | next_open: 접수 뒤 처음 열리는 장의 시가로 체결
    fill_timing: Mapped[str] = mapped_column(String(20), default="last_close")
    # 주문할 때 알 수 있었던 마지막 종가와 그 날짜
    reference_price: Mapped[Decimal | None] = mapped_column(MONEY)
    reference_date: Mapped[date | None] = mapped_column(Date)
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
