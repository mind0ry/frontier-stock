"""모의 계좌 현금배당: 배당락 전 체결과 분할 이력으로 자격을 복원하고 지급일 이후 한 번만 현금을 반영한다."""

import uuid
from collections import defaultdict
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import BigInteger, Boolean, Date, DateTime, ForeignKey, ForeignKeyConstraint, String, select
from sqlalchemy.orm import Mapped, Session, mapped_column

from frontier_analytics.fundamentals.dividends import CashDividend, market_day
from frontier_analytics.paper_trading.corporate_actions import PaperCorporateAction
from frontier_analytics.paper_trading.models import MONEY, PaperAccount, PaperOrder
from frontier_analytics.storage.base import Base


class PaperDividendPayment(Base):
    __tablename__ = "paper_dividend_payments"
    __table_args__ = (ForeignKeyConstraint(
        ("instrument_id", "ex_date", "synthetic"), ("cash_dividends.instrument_id", "cash_dividends.ex_date", "cash_dividends.synthetic"),
    ),)

    account_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("paper_accounts.id"), primary_key=True)
    instrument_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    ex_date: Mapped[date] = mapped_column(Date, primary_key=True)
    synthetic: Mapped[bool] = mapped_column(Boolean, primary_key=True)
    shares: Mapped[int] = mapped_column(BigInteger)
    amount: Mapped[Decimal] = mapped_column(MONEY)
    credited_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


def apply_paper_dividends(session: Session, account: PaperAccount, synthetic_sources: tuple[str, ...], now: datetime) -> None:
    """계좌 잠금으로 지급 이력과 현금 변경을 원자적으로 처리한다. 커밋은 호출자가 한다."""
    session.get(PaperAccount, account.id, with_for_update=True, populate_existing=True)
    order, div, payment = PaperOrder, CashDividend, PaperDividendPayment
    filled = select(order).where(order.account_id == account.id, order.status.in_(order.EXECUTED), order.created_at <= now)
    paid = select(payment.account_id).where(payment.account_id == account.id, payment.instrument_id == div.instrument_id,
                                           payment.ex_date == div.ex_date, payment.synthetic == div.synthetic).exists()
    query = select(div).where(div.instrument_id.in_(filled.with_only_columns(order.instrument_id)),
                              div.currency == account.currency, div.pay_date <= market_day(now, account.currency),
                              div.available_at <= now, ~paid)
    if not account.allow_synthetic:
        query = query.where(div.synthetic.is_(False))
    dividends = list(session.scalars(query))
    if not dividends:
        return

    orders, adjustments = defaultdict(list), defaultdict(list)
    for fill in session.scalars(filled):
        # 다음 장 시가로 체결된 주문은 접수일이 아니라 체결된 거래일부터 보유한 것이다
        day = fill.price_date if fill.fill_timing == "next_open" else market_day(fill.created_at, account.currency)
        orders[fill.instrument_id].append((day, fill))
    for action in session.scalars(select(PaperCorporateAction).where(PaperCorporateAction.account_id == account.id)):
        adjustments[action.instrument_id].append(action)
    for item in dividends:
        entitled = [fill for day, fill in orders[item.instrument_id] if day < item.ex_date]
        cohorts = {fill.price_source in synthetic_sources for fill in entitled}
        if cohorts != {item.synthetic}:
            continue
        shares = sum(fill.filled_quantity if fill.side == "buy" else -fill.filled_quantity for fill in entitled)
        shares += sum(a.quantity_delta for a in adjustments[item.instrument_id] if a.ex_date <= item.ex_date)
        if shares > 0:
            amount = item.amount_per_share * shares
            account.cash += amount
            session.add(PaperDividendPayment(account_id=account.id, instrument_id=item.instrument_id, ex_date=item.ex_date,
                                             synthetic=item.synthetic, shares=shares, amount=amount, credited_at=now))
