"""계좌 원장: 증권사 체결을 현금·보유·실현손익에 한 번만 반영한다."""

from decimal import Decimal

from sqlalchemy.orm import Session

from frontier_execution.brokers.base import BrokerFill
from frontier_execution.storage.models import Account, Fill, OrderIntent, Position


def apply_fill(session: Session, account: Account, intent: OrderIntent, fill: BrokerFill) -> bool:
    """account와 intent는 잠겨 있어야 한다. 이미 반영한 체결이면 False."""
    if session.get(Fill, fill.fill_id) is not None:
        return False
    position = session.get(Position, (account.id, intent.instrument_id))
    if position is None:
        position = Position(account_id=account.id, instrument_id=intent.instrument_id, quantity=0, avg_price=Decimal(0))
        session.add(position)
    amount, costs = fill.price * fill.quantity, fill.fee + fill.tax
    if intent.side == "buy":
        total = position.quantity + fill.quantity
        position.avg_price = (position.avg_price * position.quantity + amount) / total
        position.quantity = total
        account.cash -= amount + costs
        realized = -costs
    else:
        realized = (fill.price - position.avg_price) * fill.quantity - costs
        position.quantity -= fill.quantity
        account.cash += amount - costs
    before = intent.filled_quantity
    intent.filled_quantity = before + fill.quantity
    intent.avg_fill_price = ((intent.avg_fill_price or Decimal(0)) * before + amount) / intent.filled_quantity
    session.add(Fill(broker_fill_id=fill.fill_id, intent_id=intent.id, quantity=fill.quantity, price=fill.price,
                     fee=fill.fee, tax=fill.tax, realized_pnl=realized, filled_at=fill.filled_at))
    session.flush()
    return True
