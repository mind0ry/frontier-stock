"""출금 예정 금액: CEO가 곧 뺄 돈을 계좌에 잡아 두면 그만큼은 매수에 쓰지 않고, 현금이 모자라면 보유 종목을 팔아 마련한다. 가상 주문만 낸다.

파는 방법: 팔 수 있는 보유 종목을 평가액 비중대로 조금씩 판다. 특정 종목을 골라 팔면 전략의 구성이 바뀌고, 한 종목을 많이 팔면
거래량 한도에 걸리기 쉽다. 비중대로 팔면 남은 구성이 그대로이고 종목마다 파는 양이 가장 작다.
- 주문은 다음 장 시가에 체결된다. 그 사이 가격이 내리거나 비용이 들 것을 감안해 조금 넉넉히 판다(SELL_BUFFER).
- 이미 대기 중인 매도 주문의 예상 금액은 빼고 계산한다. 거래량 한도로 덜 팔리면 매일 평가액을 기록할 때 모자란 만큼 다시 판다.
- 금액을 바꾸거나 풀면 아직 장이 열리지 않은 출금용 매도 주문을 취소하고 다시 계산한다. 이미 장이 열린 주문은 취소하지 않는다.
- 실제 출금은 이 프로그램이 하지 않는다. CEO가 출금했다고 알리면 withdraw가 계좌의 현금에서 빼고 기록한다.
"""

import uuid
from datetime import datetime, timedelta, timezone
from decimal import ROUND_UP, Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from frontier_analytics.backtest.engine import CostModel
from frontier_analytics.errors import Conflict, DomainError, NotFound
from frontier_analytics.instruments.calendar import next_open_day
from frontier_analytics.paper_trading.allocation import open_day_trades
from frontier_analytics.paper_trading.models import PaperAccount, PaperCashFlow
from frontier_analytics.paper_trading.service import (
    STALE_DAYS,
    OrderRequest,
    apply_corporate_actions,
    latest_price,
    pending_orders,
    place_order,
    valuation,
)

CLIENT_REF = "reserve"
# 다음 장 시가가 오늘 종가보다 내릴 때를 대비한 여유 (검증 전 가정)
SELL_BUFFER = Decimal("0.03")


def raise_cash(session: Session, account: PaperAccount, costs: CostModel, synthetic_sources: tuple[str, ...],
               now: datetime) -> list[dict[str, Any]]:
    """출금 예정 금액보다 현금이 모자라면 보유 종목을 비중대로 판다. 반환: 낸 주문. 커밋은 호출자."""
    if account.reserved_cash <= 0:
        return []
    # 동시에 두 번 팔지 않도록 계좌를 잠그고 다시 읽는다
    session.flush()
    session.get(PaperAccount, account.id, with_for_update=True, populate_existing=True)
    apply_corporate_actions(session, account, synthetic_sources, now, commit=False)
    waiting = pending_orders(session, account.id)
    expected = sum((o.quantity * o.reference_price * (1 - SELL_BUFFER) for o in waiting if o.side == "sell" and o.reference_price),
                   Decimal(0))
    # 단타로 산 종목은 오늘 안에 팔린다: 따로 팔지 않고 들어올 돈으로 센다
    trading = open_day_trades(session, account.id)
    current = valuation(session, account, synthetic_sources, now)["positions"]
    expected += sum((p["market_value"] * (1 - SELL_BUFFER) for p in current if p["instrument_id"] in trading), Decimal(0))
    shortfall = account.reserved_cash - account.cash - expected
    if shortfall <= 0:
        return []
    busy = {o.instrument_id for o in waiting} | trading.keys()

    def sellable(position: dict[str, Any]) -> bool:
        if position["instrument_id"] in busy or position["last_price"] <= 0:
            return False
        bar = latest_price(session, position["instrument_id"], now, synthetic_sources, account.allow_synthetic, account.data_source)
        return bar is not None and now - bar.available_at <= timedelta(days=STALE_DAYS)

    held = [p for p in current if sellable(p)]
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
        order, _ = place_order(
            session, OrderRequest(account.id, p["instrument_id"], "sell", quantity, client_ref=CLIENT_REF, fill_timing="next_open"),
            costs, synthetic_sources, now=now, commit=False)
        orders.append({"instrument_id": order.instrument_id, "name": p.get("name"), "side": order.side, "quantity": order.quantity,
                       "status": order.status, "reject_reason": order.reject_reason, "order_id": str(order.id)})
    return orders


def cancel_waiting(session: Session, account: PaperAccount, now: datetime) -> int:
    """아직 장이 열리지 않은 출금용 매도 주문을 취소한다. 반환: 취소한 수."""
    count = 0
    for order in pending_orders(session, account.id):
        # 주문 뒤 처음 열리는 장이 지금 기준과 같으면 아직 체결될 장이 열리지 않은 것이다
        if order.client_ref == CLIENT_REF and next_open_day(account.currency, order.created_at) == next_open_day(account.currency, now):
            order.status, order.reject_reason = "rejected", "withdrawal amount changed before the open"
            count += 1
    session.flush()
    return count


def set_reserve(session: Session, account_id: uuid.UUID, amount: Decimal, note: str | None, costs: CostModel,
                synthetic_sources: tuple[str, ...], now: datetime | None = None) -> tuple[PaperAccount, list[dict[str, Any]]]:
    """출금 예정 금액을 정하고(0이면 해제) 모자란 현금을 마련할 매도 주문을 낸다."""
    account = session.get(PaperAccount, account_id, with_for_update=True)
    if account is None:
        raise NotFound(f"paper account {account_id} not found")
    now = now or account.replay_clock or datetime.now(timezone.utc)
    apply_corporate_actions(session, account, synthetic_sources, now, commit=False)
    equity = valuation(session, account, synthetic_sources, now)["equity"]
    if amount > equity:
        raise DomainError(f"reserve {amount} exceeds account equity {equity:.2f}")
    account.reserved_cash, account.reserve_note = amount, (note if amount > 0 else None)
    cancel_waiting(session, account, now)
    orders = raise_cash(session, account, costs, synthetic_sources, now)
    session.commit()
    session.refresh(account)
    return account, orders


def _known(session: Session, key: str | None, account_id: uuid.UUID, kind: str, amount: Decimal | None) -> PaperCashFlow | None:
    """같은 키로 이미 기록한 입출금. 내용이 다르면 거절한다."""
    done = session.scalar(select(PaperCashFlow).where(PaperCashFlow.idempotency_key == key)) if key else None
    if done and (done.account_id != account_id or done.kind != kind or (amount is not None and done.amount != amount)):
        raise Conflict("Idempotency-Key was used with a different cash flow")
    return done


def _locked(session: Session, account_id: uuid.UUID) -> PaperAccount:
    account = session.get(PaperAccount, account_id, with_for_update=True, populate_existing=True)
    if account is None:
        raise NotFound(f"paper account {account_id} not found")
    return account


def _record(session: Session, account: PaperAccount, kind: str, amount: Decimal, equity: Decimal, note: str | None, key: str | None,
            now: datetime) -> tuple[PaperAccount, PaperCashFlow]:
    """현금을 바꾸고 수익률 보정 배수를 쌓은 뒤 저장한다."""
    out = amount if kind == "withdrawal" else -amount
    account.flow_factor *= equity / (equity - out)
    account.cash -= out
    account.withdrawn += out
    flow = PaperCashFlow(id=uuid.uuid4(), account_id=account.id, kind=kind, amount=amount, equity_before=equity, note=note,
                         idempotency_key=key, recorded_at=now)
    session.add(flow)
    session.commit()
    session.refresh(account)
    return account, flow


def list_cash_flows(session: Session, account_id: uuid.UUID, limit: int = 100) -> list[PaperCashFlow]:
    """계좌의 입출금 기록 (최근부터)."""
    if session.get(PaperAccount, account_id) is None:
        raise NotFound(f"paper account {account_id} not found")
    return list(session.scalars(select(PaperCashFlow).where(PaperCashFlow.account_id == account_id)
                                .order_by(PaperCashFlow.recorded_at.desc()).limit(limit)))


def withdraw(session: Session, account_id: uuid.UUID, amount: Decimal | None, note: str | None, synthetic_sources: tuple[str, ...],
             idempotency_key: str | None = None, now: datetime | None = None) -> tuple[PaperAccount, PaperCashFlow]:
    """CEO가 실제로 출금한 금액을 계좌의 현금에서 뺀다. amount가 없으면 출금 예정 금액 전부. 같은 키로 다시 오면 한 번만 뺀다."""
    account = _locked(session, account_id)
    if done := _known(session, idempotency_key, account_id, "withdrawal", amount):
        return account, done
    now = now or account.replay_clock or datetime.now(timezone.utc)
    apply_corporate_actions(session, account, synthetic_sources, now, commit=False)
    amount = account.reserved_cash if amount is None else amount
    equity = valuation(session, account, synthetic_sources, now)["equity"]
    if amount <= 0:
        raise DomainError("nothing to withdraw: give an amount or reserve one first")
    if amount > account.cash:
        raise DomainError(f"withdrawal {amount} exceeds cash {account.cash:.2f}")
    if amount >= equity:
        # 평가액이 0이 되면 그 뒤의 수익률을 계산할 수 없다
        raise DomainError("cannot withdraw the whole account")
    account.reserved_cash = max(account.reserved_cash - amount, Decimal(0))
    if account.reserved_cash == 0:
        account.reserve_note = None
        cancel_waiting(session, account, now)
    return _record(session, account, "withdrawal", amount, equity, note, idempotency_key, now)


def deposit(session: Session, account_id: uuid.UUID, amount: Decimal, note: str | None, synthetic_sources: tuple[str, ...],
            idempotency_key: str | None = None, now: datetime | None = None) -> tuple[PaperAccount, PaperCashFlow]:
    """CEO가 더 넣은 돈을 계좌의 현금에 더한다. 전략은 다음에 종목을 바꿀 때 이 돈까지 나눠 담는다."""
    account = _locked(session, account_id)
    if done := _known(session, idempotency_key, account_id, "deposit", amount):
        return account, done
    now = now or account.replay_clock or datetime.now(timezone.utc)
    apply_corporate_actions(session, account, synthetic_sources, now, commit=False)
    equity = valuation(session, account, synthetic_sources, now)["equity"]
    if amount <= 0 or equity <= 0:
        raise DomainError("deposit must be positive and the account must have value")
    return _record(session, account, "deposit", amount, equity, note, idempotency_key, now)
