"""모의 계좌의 권리 조정: 액면분할·병합 등이 있으면 보유 수량과 평균단가를 같은 가치로 바꾼다(단주는 현금 지급).

(계좌, 종목, 기준일)마다 한 번만 적용한다. 주문·전략 실행·평가액 기록 직전에 호출하므로 가격만 바뀌고 수량이 그대로인
상태로 거래되지 않는다. 권리락도 같은 방식으로 가치를 보존하는 근사이며 실제 청약·배정은 다루지 않는다.
"""

import uuid
from datetime import date, datetime
from decimal import ROUND_DOWN, Decimal

from sqlalchemy import BigInteger, Date, DateTime, ForeignKey, Numeric, func, select
from sqlalchemy.orm import Mapped, Session, mapped_column

from frontier_analytics.paper_trading.models import MONEY, PaperAccount, PaperOrder, PaperPosition
from frontier_analytics.storage.adjustments import load
from frontier_analytics.storage.base import Base
from frontier_analytics.storage.market_data import DailyBarRecord

# 저장된 비율(소수 10자리)의 반올림 오차 한도
_RATIO_ERROR = Decimal("0.0000000001")


class PaperCorporateAction(Base):
    __tablename__ = "paper_corporate_actions"

    account_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("paper_accounts.id"), primary_key=True)
    instrument_id: Mapped[str] = mapped_column(ForeignKey("instruments.instrument_id"), primary_key=True)
    ex_date: Mapped[date] = mapped_column(Date, primary_key=True)
    ratio: Mapped[Decimal] = mapped_column(Numeric(20, 10))
    quantity_delta: Mapped[int] = mapped_column(BigInteger)
    cash_in_lieu: Mapped[Decimal] = mapped_column(MONEY)
    applied_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


def split_quantity(quantity: int, ratio: Decimal) -> tuple[int, Decimal]:
    """반환: (조정 후 수량, 1주 미만 단주)."""
    exact = quantity / ratio
    # 1/7처럼 나누어떨어지지 않는 비율 때문에 1주가 모자라지 않게 오차만큼 여유를 둔다
    whole = int((exact + exact * _RATIO_ERROR / ratio).to_integral_value(ROUND_DOWN))
    return whole, max(exact - whole, Decimal(0))


def apply_to_position(session: Session, account: PaperAccount, instrument_id: str, bar: DailyBarRecord) -> int:
    """bar(최근 일봉)까지 있었던 조정 중 아직 적용하지 않은 것을 적용한다. 반환: 적용 건수. 커밋은 호출자 책임."""
    adjustments = [a for a in load(session, instrument_id, bar.source) if a.ex_date <= bar.trade_date]
    if not adjustments:
        return 0
    # 같은 계좌에 동시에 적용하지 않도록 계좌 행을 먼저 잠근다
    session.get(PaperAccount, account.id, with_for_update=True, populate_existing=True)
    position = session.get(PaperPosition, (account.id, instrument_id), with_for_update=True, populate_existing=True)
    if position is None or position.quantity <= 0:
        return 0
    done = {a.ex_date: a.quantity_delta for a in session.scalars(select(PaperCorporateAction).where(
        PaperCorporateAction.account_id == account.id, PaperCorporateAction.instrument_id == instrument_id))}
    fills = session.execute(select(PaperOrder.price_date, PaperOrder.side, PaperOrder.filled_quantity).where(
        PaperOrder.account_id == account.id, PaperOrder.instrument_id == instrument_id,
        PaperOrder.status.in_(PaperOrder.EXECUTED))).all()
    count = 0
    for item in adjustments:
        if item.ex_date in done:
            continue
        # 기준일 전에 산 수량만 조정한다 (기준일 이후 가격으로 산 것은 이미 새 기준이다)
        held = sum(q if side == "buy" else -q for day, side, q in fills if day < item.ex_date)
        held = min(held + sum(delta for day, delta in done.items() if day < item.ex_date), position.quantity)
        if held <= 0:
            continue
        whole, fraction = split_quantity(held, item.ratio)
        delta, cash = whole - held, fraction * bar.close
        cost, total = position.avg_price * position.quantity, position.quantity + delta
        position.quantity, position.avg_price = total, max(cost - cash, Decimal(0)) / total if total else Decimal(0)
        account.cash += cash
        session.add(PaperCorporateAction(account_id=account.id, instrument_id=instrument_id, ex_date=item.ex_date,
                                         ratio=item.ratio, quantity_delta=delta, cash_in_lieu=cash))
        done[item.ex_date] = delta
        count += 1
    session.flush()
    return count
