"""전략 연결 모의 계좌 실행: 계좌에 지정된 전략·종목으로 오늘 신호를 계산해 목표 비중(신호 / 종목 수)에 맞도록 가상 주문을 낸다.

같은 기준일에 다시 실행해도 주문이 중복되지 않도록 Idempotency-Key = strategy:<계좌>:<기준 거래일>:<종목>.
방향은 키에 넣지 않는다: 체결 비용으로 평가액이 줄어 재실행 때 반대 방향 주문이 나가는 것을 막는다.
주문은 다음 장 시가에 체결되므로(백테스트와 같은 가정) 아직 대기 중인 종목은 새 주문을 내지 않는다.
거래량 한도로 못 채운 수량은 다음 기준일에 목표 비중을 다시 계산해 이어서 주문한다.
매도를 먼저 처리해 현금을 확보한다. 실제 주문은 없다. 정기 실행은 core 일정 또는 외부 호출로 트리거한다.
"""

import uuid
from datetime import datetime, timezone
from decimal import ROUND_DOWN, Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from frontier_analytics.backtest.engine import CostModel
from frontier_analytics.errors import Conflict, DomainError, NotFound
from frontier_analytics.paper_trading.models import PaperAccount, PaperPosition
from frontier_analytics.paper_trading.service import (
    OrderRequest,
    apply_corporate_actions,
    pending_orders,
    place_order,
    valuation,
)
from frontier_analytics.storage.market_data import DailyBarRecord
from frontier_analytics.storage.adjustments import adjusted_bars
from frontier_analytics.strategy_engine.base import Bar, build_strategy

LOOKBACK_BARS = 250


def _recent_bars(session: Session, account: PaperAccount, instrument_id: str, now: datetime,
                 synthetic_sources: tuple[str, ...]) -> list[DailyBarRecord]:
    query = (
        select(DailyBarRecord)
        .where(DailyBarRecord.instrument_id == instrument_id, DailyBarRecord.adjusted.is_(False),
               DailyBarRecord.available_at <= now)
        .order_by(DailyBarRecord.trade_date.desc())
        .limit(LOOKBACK_BARS)
    )
    if account.data_source:
        query = query.where(DailyBarRecord.source == account.data_source)
    elif not account.allow_synthetic:
        query = query.where(DailyBarRecord.source.not_in(synthetic_sources))
    rows = list(reversed(list(session.scalars(query))))
    # 출처가 섞이면 가장 최근 일봉의 출처만 쓴다 (서로 다른 가격 계열로 신호를 만들지 않는다)
    return [r for r in rows if r.source == rows[-1].source] if rows else []


def run_strategy(
    session: Session,
    account_id: uuid.UUID,
    costs: CostModel,
    synthetic_sources: tuple[str, ...],
    now: datetime | None = None,
) -> dict[str, Any]:
    account = session.get(PaperAccount, account_id)
    if account is None:
        raise NotFound(f"paper account {account_id} not found")
    if account.replay_clock is not None and now is None:
        raise DomainError("replay account runs its strategy when the clock advances")
    now = now or datetime.now(timezone.utc)
    if not account.strategy or not account.instrument_ids:
        raise DomainError("account has no strategy or instruments")
    apply_corporate_actions(session, account, synthetic_sources, now)
    strategy = build_strategy(account.strategy, account.strategy_params or {})
    equity = valuation(session, account, synthetic_sources, now)["equity"]
    waiting = {o.instrument_id: o.idempotency_key for o in pending_orders(session, account.id)}
    n = len(account.instrument_ids)

    plans = []
    for instrument_id in account.instrument_ids:
        rows = _recent_bars(session, account, instrument_id, now, synthetic_sources)
        if not rows:
            plans.append({"instrument_id": instrument_id, "skipped": "no bars"})
            continue
        bars = [Bar(r.trade_date.isoformat(), r.open, r.high, r.low, r.close, r.volume) for r in adjusted_bars(session, rows)]
        signal = min(max(strategy.target_weight(bars), Decimal(0)), Decimal(1))
        last = rows[-1]
        # 슬리피지·수수료를 포함한 예상 매수가로 수량을 잡아 현금 부족 거절을 피한다.
        est_price = last.close * (1 + CostModel.rate(costs.slippage_bps)) * (1 + CostModel.rate(costs.commission_bps))
        target = int((equity * signal / n / est_price).to_integral_value(ROUND_DOWN)) if last.close > 0 else 0
        position = session.get(PaperPosition, (account.id, instrument_id))
        current = position.quantity if position else 0
        plans.append({"instrument_id": instrument_id, "signal": str(signal), "as_of_trade_date": last.trade_date.isoformat(),
                      "current": current, "target": target})

    orders = []
    # 매도 먼저, 그다음 매수
    for plan in sorted((p for p in plans if "target" in p), key=lambda p: p["target"] - p["current"]):
        delta = plan["target"] - plan["current"]
        if delta == 0:
            continue
        side = "buy" if delta > 0 else "sell"
        key = f"strategy:{account.id}:{plan['as_of_trade_date']}:{plan['instrument_id']}"
        if waiting.get(plan["instrument_id"], key) != key:
            orders.append({"instrument_id": plan["instrument_id"], "side": side, "skipped": "previous order is still pending"})
            continue
        try:
            order, _ = place_order(
                session,
                OrderRequest(account.id, plan["instrument_id"], side, abs(delta), client_ref=f"strategy:{account.strategy}",
                             fill_timing="next_open"),
                costs, synthetic_sources, idempotency_key=key, now=now,
            )
        except Conflict:
            # 같은 기준일·종목으로 이미 다른 주문을 냈다: 하루 한 번만 주문한다.
            orders.append({"instrument_id": plan["instrument_id"], "side": side, "skipped": "already ordered for this trade date"})
            continue
        orders.append({"instrument_id": order.instrument_id, "side": order.side, "quantity": order.quantity,
                       "filled_quantity": order.filled_quantity,
                       "status": order.status, "reject_reason": order.reject_reason, "order_id": str(order.id)})
    return {"account_id": str(account.id), "strategy": account.strategy, "plans": plans, "orders": orders,
            "run_at": now.isoformat()}
