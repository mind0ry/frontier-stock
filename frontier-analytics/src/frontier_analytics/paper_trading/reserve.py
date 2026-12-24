"""출금 예정 금액: CEO가 곧 뺄 돈을 계좌에 잡아 두면 그만큼은 매수에 쓰지 않고, 현금이 모자라면 보유 종목을 팔아 마련한다. 가상 주문만 낸다.

파는 방법: 팔 수 있는 보유 종목을 평가액 비중대로 조금씩 판다. 특정 종목을 골라 팔면 전략의 구성이 바뀌고, 한 종목을 많이 팔면
거래량 한도에 걸리기 쉽다. 비중대로 팔면 남은 구성이 그대로이고 종목마다 파는 양이 가장 작다.
- 주문은 다음 장 시가에 체결된다. 그 사이 가격이 내리거나 비용이 들 것을 감안해 조금 넉넉히 판다(SELL_BUFFER).
- 이미 대기 중인 매도 주문의 예상 금액은 빼고 계산한다. 거래량 한도로 덜 팔리면 다음 실행 때 모자란 만큼 다시 판다.
- 실제 출금은 이 프로그램이 하지 않는다. 출금한 뒤에는 금액을 0으로 되돌린다.
"""

import uuid
from datetime import datetime, timezone
from decimal import ROUND_UP, Decimal
from typing import Any

from sqlalchemy.orm import Session

from frontier_analytics.backtest.engine import CostModel
from frontier_analytics.errors import Conflict, DomainError, NotFound
from frontier_analytics.paper_trading.models import PaperAccount
from frontier_analytics.paper_trading.service import OrderRequest, apply_corporate_actions, pending_orders, place_order, valuation

CLIENT_REF = "reserve"
# 다음 장 시가가 오늘 종가보다 내릴 때를 대비한 여유 (검증 전 가정)
SELL_BUFFER = Decimal("0.03")


def raise_cash(session: Session, account: PaperAccount, costs: CostModel, synthetic_sources: tuple[str, ...],
               now: datetime) -> list[dict[str, Any]]:
    """출금 예정 금액보다 현금이 모자라면 보유 종목을 비중대로 판다. 반환: 낸 주문. 커밋은 호출자."""
    if account.reserved_cash <= 0:
        return []
    apply_corporate_actions(session, account, synthetic_sources, now, commit=False)
    waiting = pending_orders(session, account.id)
    expected = sum((o.quantity * o.reference_price * (1 - SELL_BUFFER) for o in waiting if o.side == "sell" and o.reference_price),
                   Decimal(0))
    shortfall = account.reserved_cash - account.cash - expected
    if shortfall <= 0:
        return []
    busy = {o.instrument_id for o in waiting}
    held = [p for p in valuation(session, account, synthetic_sources, now)["positions"]
            if p["price_date"] is not None and p["instrument_id"] not in busy and p["last_price"] > 0]
    total = sum((p["market_value"] for p in held), Decimal(0))
    if total <= 0:
        return []
    cost = CostModel.rate(costs.slippage_bps + costs.commission_bps + costs.sell_tax_bps)
    fraction = min(Decimal(1), shortfall / (1 - cost - SELL_BUFFER) / total)
    orders = []
    for p in held:
        quantity = min(p["quantity"], int((p["quantity"] * fraction).to_integral_value(ROUND_UP)))
        if quantity < 1:
            continue
        try:
            order, _ = place_order(
                session, OrderRequest(account.id, p["instrument_id"], "sell", quantity, client_ref=CLIENT_REF, fill_timing="next_open"),
                costs, synthetic_sources, idempotency_key=f"reserve:{account.id}:{p['price_date'].isoformat()}:{p['instrument_id']}",
                now=now, commit=False)
        except Conflict:
            # 같은 기준일에 이 종목을 이미 한 번 팔았다. 다음 기준일에 모자란 만큼 다시 판다
            continue
        orders.append({"instrument_id": order.instrument_id, "name": p.get("name"), "side": order.side, "quantity": order.quantity,
                       "status": order.status, "reject_reason": order.reject_reason, "order_id": str(order.id)})
    return orders


def set_reserve(session: Session, account_id: uuid.UUID, amount: Decimal, note: str | None, costs: CostModel,
                synthetic_sources: tuple[str, ...]) -> tuple[PaperAccount, list[dict[str, Any]]]:
    """출금 예정 금액을 정하고(0이면 해제) 모자란 현금을 마련할 매도 주문을 낸다."""
    account = session.get(PaperAccount, account_id, with_for_update=True)
    if account is None:
        raise NotFound(f"paper account {account_id} not found")
    now = account.replay_clock or datetime.now(timezone.utc)
    equity = valuation(session, account, synthetic_sources, now)["equity"]
    if amount > equity:
        raise DomainError(f"reserve {amount} exceeds account equity {equity:.2f}")
    account.reserved_cash, account.reserve_note = amount, (note if amount > 0 else None)
    orders = raise_cash(session, account, costs, synthetic_sources, now)
    session.commit()
    session.refresh(account)
    return account, orders
