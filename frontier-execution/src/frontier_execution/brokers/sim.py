"""시뮬레이션 증권사: 외부로 아무것도 보내지 않는다. 자체 sim_* 테이블과 별도 트랜잭션을 써서 실제 증권사처럼 우리 장부와 따로 움직인다.

체결 가정: 최근 가격에 슬리피지를 더해 접수 즉시 체결한다. 지정가가 그 가격보다 불리하면 체결하지 않고 남겨 둔다.
한 계좌가 한 종목에서 하루에 체결하는 수량은 평균 거래량의 일정 비율까지다. 넘는 수량은 남아 있다가 거래소 현지 날짜가 바뀌면 만료된다.
평균 거래량을 모르면 전량 체결한다. 호가 단위와 장중 가격 변화는 반영하지 않아, 남은 수량이 당일에 더 체결되지는 않는다.
"""

import uuid
from collections.abc import Callable
from datetime import datetime, time, timezone
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from frontier_execution.brokers.base import Balance, BrokerFill, BrokerOrder, BrokerRejected, NewOrder
from frontier_execution.config import Settings
from frontier_execution.risk.rules import MARKET_HOURS, exchange_of
from frontier_execution.storage.models import SimAccount, SimFill, SimOrder

_BPS = Decimal(10000)
_UNIT = Decimal("0.000001")


def _day_start(instrument_id: str, now: datetime) -> datetime:
    """거래소 현지 날짜가 시작된 시각."""
    exchange = exchange_of(instrument_id)
    tz = MARKET_HOURS[exchange[1]][0] if exchange else timezone.utc
    return datetime.combine(now.astimezone(tz).date(), time(0), tzinfo=tz)


class SimBroker:
    def __init__(self, sessions: Callable[[], Session], settings: Settings,
                 clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc)):
        self._sessions, self._settings, self._clock = sessions, settings, clock

    def _fillable(self, session: Session, order: NewOrder, now: datetime) -> int:
        """오늘 이 주문에서 체결할 수 있는 수량. 같은 날 나눠 낸 주문은 한도를 함께 쓴다."""
        if order.avg_volume is None:
            return order.quantity
        done = session.scalar(select(func.coalesce(func.sum(SimFill.quantity), 0))
                              .join(SimOrder, SimFill.client_order_id == SimOrder.client_order_id)
                              .where(SimOrder.account_id == order.account_id, SimOrder.instrument_id == order.instrument_id,
                                     SimFill.filled_at >= _day_start(order.instrument_id, now)))
        return min(order.quantity, max(0, int(order.avg_volume * self._settings.sim_max_volume_ratio) - int(done)))

    def open_account(self, account_id: uuid.UUID, cash: Decimal) -> None:
        with self._sessions() as session:
            session.merge(SimAccount(account_id=account_id, initial_cash=cash))
            session.commit()

    def submit(self, order: NewOrder) -> None:
        with self._sessions() as session:
            if session.get(SimAccount, order.account_id, with_for_update=True) is None:
                raise BrokerRejected("unknown account")
            if session.get(SimOrder, order.client_order_id) is not None:
                raise BrokerRejected("duplicate client_order_id")
            buying = order.side == "buy"
            slip = self._settings.sim_slippage_bps / _BPS
            price = (order.market_price * (1 + slip if buying else 1 - slip)).quantize(_UNIT)
            now = self._clock()
            amount = price * order.quantity
            fee = (amount * self._settings.sim_commission_bps / _BPS).quantize(_UNIT)
            # 증권사도 잔고를 스스로 확인한다
            balance = self._balance(session, order.account_id)
            if buying and amount + fee > balance.cash:
                raise BrokerRejected("insufficient cash")
            if not buying and order.quantity > balance.positions.get(order.instrument_id, 0):
                raise BrokerRejected("insufficient position")
            limit = order.limit_price
            matched = limit is None or (price <= limit if buying else price >= limit)
            quantity = self._fillable(session, order, now) if matched else 0
            session.add(SimOrder(
                client_order_id=order.client_order_id, account_id=order.account_id, instrument_id=order.instrument_id,
                side=order.side, quantity=order.quantity, limit_price=limit, market_price=order.market_price,
                status="filled" if quantity == order.quantity else "open", created_at=now))
            session.flush()
            if quantity:
                amount = price * quantity
                fee = (amount * self._settings.sim_commission_bps / _BPS).quantize(_UNIT)
                # 거래세는 국내 매도에만 붙는다고 가정한다
                taxed = not buying and order.instrument_id.startswith(("XKRX:", "XKOS:"))
                tax = (amount * self._settings.sim_sell_tax_bps / _BPS).quantize(_UNIT) if taxed else Decimal(0)
                session.add(SimFill(id=f"sim-{order.client_order_id}-1", client_order_id=order.client_order_id,
                                    quantity=quantity, price=price, fee=fee, tax=tax, filled_at=now))
            session.commit()

    def get_order(self, client_order_id: str) -> BrokerOrder | None:
        with self._sessions() as session:
            order = session.get(SimOrder, client_order_id, with_for_update=True)
            if order is None:
                return None
            if order.status == "open" and order.created_at < _day_start(order.instrument_id, self._clock()):
                order.status = "expired"
                session.flush()
            expired = order.status == "expired"
            fills = session.scalars(select(SimFill).where(SimFill.client_order_id == client_order_id).order_by(SimFill.id))
            result = BrokerOrder("cancelled" if expired else order.status,
                                 [BrokerFill(f.id, f.quantity, f.price, f.fee, f.tax, f.filled_at) for f in fills],
                                 "day order expired with unfilled quantity" if expired else None)
            session.commit()
            return result

    def cancel(self, client_order_id: str) -> None:
        with self._sessions() as session:
            order = session.get(SimOrder, client_order_id, with_for_update=True)
            if order is not None and order.status == "open":
                order.status = "cancelled"
            session.commit()

    def balance(self, account_id: uuid.UUID) -> Balance:
        with self._sessions() as session:
            return self._balance(session, account_id)

    @staticmethod
    def _balance(session: Session, account_id: uuid.UUID) -> Balance:
        cash, positions = session.get_one(SimAccount, account_id).initial_cash, {}
        rows = session.execute(select(SimOrder.instrument_id, SimOrder.side, SimFill)
                               .join(SimFill, SimFill.client_order_id == SimOrder.client_order_id)
                               .where(SimOrder.account_id == account_id))
        for instrument_id, side, fill in rows:
            sign = 1 if side == "buy" else -1
            cash -= sign * fill.price * fill.quantity + fill.fee + fill.tax
            positions[instrument_id] = positions.get(instrument_id, 0) + sign * fill.quantity
        return Balance(cash, {k: v for k, v in positions.items() if v})
