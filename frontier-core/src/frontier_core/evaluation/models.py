"""decision_evaluations 테이블 모델: 투자 판단을 일정 기간 뒤 가격으로 평가한 결과 (판단·기간마다 1건)."""

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, Numeric, String, Text, UniqueConstraint, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column

from frontier_core.storage.base import Base


class DecisionEvaluation(Base):
    __tablename__ = "decision_evaluations"
    __table_args__ = (UniqueConstraint("decision_id", "horizon_days", name="uq_decision_evaluations_horizon"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    decision_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("decisions.id"))
    # 판단 시각부터 평가 시각까지의 달력 일수
    horizon_days: Mapped[int] = mapped_column(Integer)
    # evaluated | no_data(가격을 구할 수 없어 평가하지 않음)
    status: Mapped[str] = mapped_column(String(20))
    base_close: Mapped[Decimal | None] = mapped_column(Numeric(20, 6))
    base_date: Mapped[date | None] = mapped_column(Date)
    eval_close: Mapped[Decimal | None] = mapped_column(Numeric(20, 6))
    eval_date: Mapped[date | None] = mapped_column(Date)
    price_return: Mapped[Decimal | None] = mapped_column(Numeric(12, 6))
    # 같은 두 거래일 사이 시장 기준 ETF의 수익률. 가격이 없거나 거래일이 다르면 비어 있다
    benchmark_id: Mapped[str | None] = mapped_column(String(50))
    market_return: Mapped[Decimal | None] = mapped_column(Numeric(12, 6))
    # 방향이 있는 판단(BUY·ADD·SELL)이 맞았는지. HOLD·WAIT는 None
    hit: Mapped[bool | None] = mapped_column(Boolean)
    data_source: Mapped[str | None] = mapped_column(String(50))
    synthetic: Mapped[bool] = mapped_column(Boolean, default=False)
    note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
