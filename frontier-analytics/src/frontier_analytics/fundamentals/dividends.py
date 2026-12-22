"""현금배당 저장소: 배당락일·지급일·주당 금액 및 공개·관측 시각을 종목별로 기록한다."""

from datetime import date, datetime
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import Boolean, CheckConstraint, Date, DateTime, ForeignKey, Numeric, String, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Mapped, Session, mapped_column

from frontier_analytics.errors import Conflict
from frontier_analytics.storage.base import Base

_MARKET_TZ = {"KRW": ZoneInfo("Asia/Seoul"), "USD": ZoneInfo("America/New_York")}


def market_day(at: datetime, currency: str) -> date:
    return at.astimezone(_MARKET_TZ[currency]).date()


class CashDividend(Base):
    __tablename__ = "cash_dividends"
    __table_args__ = (
        CheckConstraint("pay_date >= ex_date", name="ck_cash_dividends_dates"),
        CheckConstraint("amount_per_share > 0", name="ck_cash_dividends_amount"),
    )

    instrument_id: Mapped[str] = mapped_column(ForeignKey("instruments.instrument_id"), primary_key=True)
    ex_date: Mapped[date] = mapped_column(Date, primary_key=True)
    synthetic: Mapped[bool] = mapped_column(Boolean, primary_key=True)
    pay_date: Mapped[date] = mapped_column(Date)
    amount_per_share: Mapped[Decimal] = mapped_column(Numeric(20, 6))
    currency: Mapped[str] = mapped_column(String(3))
    source: Mapped[str] = mapped_column(String(50))
    source_ref: Mapped[str] = mapped_column(String(500))
    available_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


def register(session: Session, instrument_id: str, ex_date: date, currency: str, data: dict[str, Any]) -> CashDividend:
    """정확히 같은 등록은 기존 행을 반환한다. 기존과 다른 자료는 시점 기록을 보존하기 위해 충돌로 처리한다."""
    stmt = insert(CashDividend).values(instrument_id=instrument_id, ex_date=ex_date, currency=currency, **data)
    session.execute(stmt.on_conflict_do_nothing(index_elements=["instrument_id", "ex_date", "synthetic"]))
    dividend = session.get(CashDividend, (instrument_id, ex_date, data["synthetic"]))
    if any(getattr(dividend, field) != value for field, value in data.items()):
        raise Conflict("cash dividend differs from the existing record")
    session.commit()
    return dividend


def list_dividends(session: Session, instrument_id: str, as_of: datetime, include_synthetic: bool) -> list[CashDividend]:
    query = select(CashDividend).where(CashDividend.instrument_id == instrument_id, CashDividend.available_at <= as_of)
    if not include_synthetic:
        query = query.where(CashDividend.synthetic.is_(False))
    return list(session.scalars(query.order_by(CashDividend.ex_date.desc(), CashDividend.synthetic).limit(500)))
