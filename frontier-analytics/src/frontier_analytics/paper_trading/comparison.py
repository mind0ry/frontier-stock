"""비교 그룹 평가: 여러 모의 계좌(정량, AI 단독, 정량+AI 등)와 시장 지수를 같은 날짜 구간에서 비교한다.

모든 계좌에 평가액 기록이 있는 날짜만 쓴다. 늦게 만든 계좌가 있으면 그 계좌의 첫 기록일부터 비교하므로, 구간을 길게 보려면
계좌를 골라서 조회한다. 과거 모의 성과이며 표본이 짧으면 우열을 뜻하지 않는다. AI 호출 비용은 core에 있어 포함하지 않는다.
"""

import uuid
from collections import defaultdict
from collections.abc import Sequence
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from frontier_analytics.errors import DomainError, NotFound
from frontier_analytics.evaluation.performance import max_drawdown
from frontier_analytics.paper_trading.models import PaperAccount, PaperOrder
from frontier_analytics.paper_trading.snapshots import (
    undisturbed,
    MARKET_BENCHMARKS,
    PaperEquitySnapshot,
    market_comparison,
)


def delay_cost(orders: Sequence[PaperOrder]) -> Decimal | None:
    """다음 장 시가로 체결된 주문이 주문 당시 가격보다 평균 몇 % 불리하게 체결됐는지 (슬리피지 포함, 음수면 유리)."""
    costs = [(o.fill_price / o.reference_price - 1) * (1 if o.side == "buy" else -1)
             for o in orders if o.fill_timing == "next_open" and o.reference_price]
    return round(sum(costs, Decimal(0)) / len(costs), 6) if costs else None


def compare(session: Session, currency: str, account_ids: Sequence[uuid.UUID] = (), include_synthetic: bool = False,
            replay: bool = False) -> dict[str, Any]:
    """account_ids가 비어 있으면 비교 그룹이 지정된 계좌를 모두 비교한다. 과거 재생 계좌와 일반 계좌는 섞지 않는다."""
    clock = PaperAccount.replay_clock
    query = select(PaperAccount).order_by(PaperAccount.created_at, PaperAccount.id)
    query = query.where(PaperAccount.id.in_(account_ids)) if account_ids else query.where(
        PaperAccount.comparison_group.is_not(None), PaperAccount.currency == currency,
        clock.is_not(None) if replay else clock.is_(None))
    accounts = list(session.scalars(query))
    if missing := set(account_ids) - {a.id for a in accounts}:
        raise NotFound(f"paper accounts not found: {', '.join(sorted(map(str, missing)))}")
    if any((a.replay_clock is not None) != replay for a in accounts):
        raise DomainError("replay and normal accounts cannot be compared together")
    if any(a.currency != currency for a in accounts):
        raise DomainError(f"all accounts must use {currency}")

    snapshots: dict[uuid.UUID, dict] = defaultdict(dict)
    for row in session.scalars(select(PaperEquitySnapshot).where(
            PaperEquitySnapshot.account_id.in_([a.id for a in accounts]), PaperEquitySnapshot.equity > 0)):
        snapshots[row.account_id][row.snapshot_date] = row
    chosen, excluded = [], []
    for account in accounts:
        reason = ("synthetic data" if account.allow_synthetic and not include_synthetic
                  else None if snapshots[account.id] else "no equity snapshots")
        if reason:
            excluded.append({"account_id": account.id, "name": account.name, "reason": reason})
        else:
            chosen.append(account)
    days = sorted(set.intersection(*(set(snapshots[a.id]) for a in chosen))) if chosen else []
    result: dict[str, Any] = {"currency": currency, "start": None, "end": None, "days": len(days), "market": None,
                              "accounts": [], "excluded": excluded}
    if len(days) < 2:
        return result
    result |= {"start": days[0], "end": days[-1]}

    orders = defaultdict(list)
    for order in session.scalars(select(PaperOrder).where(
            PaperOrder.account_id.in_([a.id for a in chosen]), PaperOrder.status.in_(PaperOrder.EXECUTED))):
        # 첫날 평가액에 이미 반영된 체결과 마지막 날 뒤의 체결은 뺀다
        first, last = (snapshots[order.account_id][day] for day in (days[0], days[-1]))
        if order.fill_timing == "next_open":
            inside = (first.market_trade_date or days[0]) < order.price_date <= days[-1]
        else:
            inside = first.taken_at < order.created_at <= last.taken_at
        if inside:
            orders[order.account_id].append(order)

    benchmark = MARKET_BENCHMARKS.get(currency)
    for account in chosen:
        rows = [snapshots[account.id][day] for day in days]
        # 첫날과 마지막 날에 모두 시장 가격이 있어야 같은 구간의 비교가 된다
        market = market_comparison(session, benchmark, rows) if rows[0].market_close else {}
        market_return, excess = market.get(days[-1], (None, None))
        if market_return is not None and result["market"] is None:
            result["market"] = {"instrument_id": benchmark, "return_": market_return}
        done = orders[account.id]
        result["accounts"].append({
            "account_id": account.id, "name": account.name, "comparison_group": account.comparison_group,
            "strategy": account.strategy, "start_equity": rows[0].equity, "end_equity": rows[-1].equity,
            "return_": round(undisturbed(rows[-1]) / undisturbed(rows[0]) - 1, 6),
            "max_drawdown": max_drawdown([undisturbed(r) for r in rows]),
            "market_excess_return": excess, "orders": len(done), "trading_costs": sum((o.fee + o.tax for o in done), Decimal(0)),
            "avg_delay_cost": delay_cost(done),
        })
    result["accounts"].sort(key=lambda a: a["return_"], reverse=True)
    return result
