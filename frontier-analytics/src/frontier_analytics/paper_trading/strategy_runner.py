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
from frontier_analytics.instruments.service import get_instrument
from frontier_analytics.news_intelligence.strategy_data import load_strategy_disclosures
from frontier_analytics.paper_trading import allocation, day_trade, market_pick
from frontier_analytics.paper_trading.day_runner import run_day_trade
from frontier_analytics.paper_trading.issue_trade import run_issue_trade
from frontier_analytics.paper_trading.models import PaperAccount, PaperPosition
from frontier_analytics.paper_trading.reserve import raise_cash
from frontier_analytics.paper_trading.service import (
    OrderRequest,
    apply_corporate_actions,
    order_slippage,
    pending_orders,
    place_order,
    valuation,
)
from frontier_analytics.storage.market_data import DEFAULT_PRICE_SOURCE, DailyBarRecord
from frontier_analytics.storage.adjustments import adjusted_bars
from frontier_analytics.strategy_engine.base import Bar, CapitalRaisePause, build_strategy, signal_weight

LOOKBACK_BARS = 250
# 종목별 신호가 아니라 시장 전체에서 스스로 고르는 전략: 이름 → 실행 함수
PORTFOLIO_STRATEGIES = {market_pick.NAME: market_pick.run_market_pick, day_trade.NAME: run_day_trade,
                        allocation.ISSUE: run_issue_trade}
# 여러 방식으로 나눈 계좌(mix)는 이 순서로 실행한다. 보유와 주문이 정해진 뒤 단타가 남은 현금과 종목을 본다
MIX_PARTS = (market_pick.NAME, allocation.ISSUE, day_trade.NAME)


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
    else:
        query = query.where(DEFAULT_PRICE_SOURCE)
    if not account.allow_synthetic:
        query = query.where(DailyBarRecord.source.not_in(synthetic_sources))
    rows = list(reversed(list(session.scalars(query))))
    # 출처가 섞이면 가장 최근 일봉의 출처만 쓴다 (서로 다른 가격 계열로 신호를 만들지 않는다)
    return [r for r in rows if r.source == rows[-1].source] if rows else []


def _signal(session: Session, account: PaperAccount, strategy: Any, instrument_id: str, now: datetime,
            synthetic_sources: tuple[str, ...]) -> tuple[Decimal | None, DailyBarRecord, list[dict]] | None:
    """now까지 알 수 있었던 일봉과 공시로 계산한 (목표 비중, 기준 일봉, 경고). 일봉이 없으면 None."""
    rows = _recent_bars(session, account, instrument_id, now, synthetic_sources)
    if not rows:
        return None
    last, uses_disclosures = rows[-1], isinstance(strategy, CapitalRaisePause)
    bars = [Bar(r.trade_date.isoformat(), r.open, r.high, r.low, r.close, r.volume, r.available_at if uses_disclosures else None)
            for r in adjusted_bars(session, rows)]
    available_at, warnings = (), []
    if uses_disclosures:
        disclosures = load_strategy_disclosures(session, get_instrument(session, instrument_id), bars[-1:], strategy,
                                                last.source, last.source in synthetic_sources)
        available_at, warnings = disclosures.available_at, list(disclosures.warnings)
    return signal_weight(strategy, bars, available_at), last, warnings


def strategy_signal(session: Session, account_id: uuid.UUID, instrument_id: str, as_of: datetime,
                    synthetic_sources: tuple[str, ...]) -> dict[str, Any]:
    """전략 계좌의 규칙이 as_of에 내는 신호. 계좌와 주문은 바꾸지 않는다."""
    account = session.get(PaperAccount, account_id)
    if account is None:
        raise NotFound(f"paper account {account_id} not found")
    if not account.strategy or instrument_id not in account.instrument_ids:
        raise DomainError(f"account has no strategy for {instrument_id}")
    found = _signal(session, account, build_strategy(account.strategy, account.strategy_params or {}), instrument_id, as_of,
                    synthetic_sources)
    if found is None:
        raise NotFound(f"no bars for {instrument_id} at {as_of.isoformat()}")
    signal, last, warnings = found
    return {"instrument_id": instrument_id, "strategy": account.strategy, "signal": signal,
            "instruments": len(account.instrument_ids), "as_of_trade_date": last.trade_date, "data_source": last.source,
            "warnings": warnings}


def run_strategy(
    session: Session,
    account_id: uuid.UUID,
    costs: CostModel,
    synthetic_sources: tuple[str, ...],
    now: datetime | None = None,
    *,
    part: str | tuple[str, ...] | None = None,
    commit: bool = True,
) -> dict[str, Any]:
    """part: mix 계좌에서 이 방식만 실행한다(비우면 모두)."""
    account = session.get(PaperAccount, account_id)
    if account is None:
        raise NotFound(f"paper account {account_id} not found")
    if account.replay_clock is not None and now is None:
        raise DomainError("replay account runs its strategy when the clock advances")
    now = now or datetime.now(timezone.utc)

    def finish(outcome: dict[str, Any]) -> dict[str, Any]:
        """전략 주문을 낸 뒤에도 출금할 현금이 모자라면 판다. 먼저 팔면 그 종목들이 주문 대기 중이 되어 전략이 종목을 바꾸지 못한다."""
        reserve_orders = raise_cash(session, account, costs, synthetic_sources, now)
        if reserve_orders and commit:
            session.commit()
        return outcome | ({"reserve_orders": reserve_orders} if reserve_orders else {})

    if account.strategy == allocation.NAME:
        parts = {name: PORTFOLIO_STRATEGIES[name](session, account, costs, synthetic_sources, now, commit=commit)
                 for name in ([part] if isinstance(part, str) else part or MIX_PARTS)}
        return finish({"account_id": str(account.id), "strategy": account.strategy, "parts": parts, "run_at": now.isoformat(),
                       "plans": [p for done in parts.values() for p in done["plans"]],
                       "orders": [o for done in parts.values() for o in done["orders"]],
                       "days": [d for done in parts.values() for d in done.get("days", [])],
                       "skipped": next(iter(parts.values())).get("skipped") if isinstance(part, str) else None})
    if account.strategy in PORTFOLIO_STRATEGIES:
        return finish(PORTFOLIO_STRATEGIES[account.strategy](session, account, costs, synthetic_sources, now, commit=commit))
    if not account.strategy or not account.instrument_ids:
        raise DomainError("account has no strategy or instruments")
    apply_corporate_actions(session, account, synthetic_sources, now, commit=commit)
    strategy = build_strategy(account.strategy, account.strategy_params or {})
    # 출금 예정 금액은 투자할 돈에서 뺀다
    equity = max(valuation(session, account, synthetic_sources, now)["equity"] - account.reserved_cash, Decimal(0))
    waiting = {o.instrument_id: o.idempotency_key for o in pending_orders(session, account.id)}
    n = len(account.instrument_ids)

    plans, warnings = [], []
    for instrument_id in account.instrument_ids:
        found = _signal(session, account, strategy, instrument_id, now, synthetic_sources)
        if found is None:
            plans.append({"instrument_id": instrument_id, "skipped": "no bars"})
            continue
        signal, last, found_warnings = found
        warnings.extend(found_warnings)
        if signal is None:
            plans.append({"instrument_id": instrument_id, "signal": None, "as_of_trade_date": last.trade_date.isoformat(),
                          "skipped": "capital raise pause"})
            continue
        # 슬리피지·수수료를 포함한 예상 매수가로 수량을 잡아 현금 부족 거절을 피한다.
        slip = order_slippage(session, instrument_id, last.close, costs)
        est_price = last.close * (1 + slip) * (1 + CostModel.rate(costs.commission_bps))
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
                costs, synthetic_sources, idempotency_key=key, now=now, commit=commit,
            )
        except Conflict:
            # 같은 기준일·종목으로 이미 다른 주문을 냈다: 하루 한 번만 주문한다.
            orders.append({"instrument_id": plan["instrument_id"], "side": side, "skipped": "already ordered for this trade date"})
            continue
        orders.append({"instrument_id": order.instrument_id, "side": order.side, "quantity": order.quantity,
                       "filled_quantity": order.filled_quantity,
                       "status": order.status, "reject_reason": order.reject_reason, "order_id": str(order.id)})
    outcome = {"account_id": str(account.id), "strategy": account.strategy, "plans": plans, "orders": orders,
               "run_at": now.isoformat()}
    if warnings:
        outcome["warnings"] = warnings
    return finish(outcome)
