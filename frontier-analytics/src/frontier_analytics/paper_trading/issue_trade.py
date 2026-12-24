"""이슈 매매: 나눈 계좌(mix)의 이슈 몫. 가상 주문만 낸다.

가장 최근 이슈별 대응표(pattern_research/issues.py)에서 통했던 이슈가 새로 난 종목을 다음 장 시가에 사고,
그 이슈에서 가장 나았던 방법(며칠 보유, 이동평균, 모멘텀)으로 판다.
- 당일 매도가 나았던 이슈는 여기서 사지 않고 단타가 먼저 볼 종목으로 넘긴다(day_watch).
- confirmed는 한 자리만큼, trial(우연일 수 있음)은 반 자리만큼을 기본으로 하고, 모의매매에서 배운 배수(size)를 곱한다.
  모의매매에서 기대값이 0 이하가 된 이슈는 사지 않는다. 가상 기록은 계속 쌓이므로 회복하면 다시 산다.
- 파는 방법도 모의매매에서 더 나은 쪽(exit_now)을 쓴다. avoid 이슈가 함께 난 종목은 사지 않는다.
- 하락장에는 하락장에서도 이익이 났던 이슈만 산다.
- 근거 있는 이슈가 없으면 사지 않고 현금으로 둔다.
- 이 계좌가 실제로 사고판 결과도 이슈별로 남긴다(record). 배우는 데는 사지 못한 이슈까지 든 대응표의 live 기록을 쓴다.
사고파는 시점은 대응표의 계산과 같다. 가격 이슈는 이틀 뒤, 공시는 공개된 뒤 첫 장, 추세 매도는 꺾인 날의 이틀 뒤 시가다.
"""

import uuid
from datetime import date, datetime, timedelta
from decimal import ROUND_DOWN, Decimal
from typing import Any

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from frontier_analytics.backtest.engine import CostModel
from frontier_analytics.errors import Conflict
from frontier_analytics.instruments.calendar import is_session, next_open_day
from frontier_analytics.instruments.service import instrument_names
from frontier_analytics.paper_trading import allocation
from frontier_analytics.paper_trading.models import PaperAccount, PaperOrder
from frontier_analytics.paper_trading.service import (
    STALE_DAYS, OrderRequest, apply_corporate_actions, order_slippage, pending_orders, place_order, valuation,
)
from frontier_analytics.pattern_research import issues
from frontier_analytics.pattern_research.engine import SIGNAL_LAG, WARMUP, Panel, _fill, price_signals, universe
from frontier_analytics.pattern_research.service import KST, disclosure_signals, financial_signals, load_panel

NAME = allocation.ISSUE
CLIENT_REF = f"strategy:{NAME}"
HISTORY = timedelta(days=430)
TRIAL_SIZE = Decimal("0.5")
MAX_HISTORY = 50


def next_session(after: date) -> date:
    day = after + timedelta(days=1)
    while not is_session("XKRX", day):
        day += timedelta(days=1)
    return day


def target_session(now: datetime) -> date:
    """지금 주문하면 시가에 체결될 거래일."""
    day = next_open_day("KRW", now)
    return day if is_session("XKRX", day) else next_session(day)


def sessions_between(start: date, end: date) -> int:
    """start 뒤부터 end까지의 거래일 수."""
    return sum(is_session("XKRX", start + timedelta(days=n)) for n in range(1, (end - start).days + 1))


def find_issues(session: Session, source: str, synthetic: bool, now: datetime, target: date, synthetic_sources: tuple[str, ...],
                days: list[date], ids: list[str], panel: Panel) -> dict[str, list[str]]:
    """target 장에 살 수 있게 새로 난 이슈: 종목 → 이슈 목록."""
    eligible, _ = universe(panel)
    later = [*days]
    while later[-1] < target:
        later.append(next_session(later[-1]))
    row = later.index(target)
    found: dict[str, np.ndarray] = {}
    # 가격 이슈는 마지막 일봉의 이틀 뒤 장에만 유효하다. 자료가 늦었으면 지난 이슈를 뒤늦게 사지 않는다
    if row - SIGNAL_LAG == len(days) - 1:
        found |= {key: value[-1] for key, value in price_signals(panel, eligible).items() if key in issues.PRICE_ISSUES}
    found |= {key: value[row] for key, value in disclosure_signals(session, later, ids, synthetic, as_of=now).items()}
    found |= {key: value[row] for key, value in financial_signals(session, later, ids, synthetic_sources, synthetic, as_of=now).items()}
    result: dict[str, list[str]] = {}
    for key, hit in sorted(found.items()):
        for n in np.flatnonzero(hit & eligible[-1]):
            result.setdefault(ids[n], []).append(key)
    return result


def should_sell(plan: dict[str, Any], bought: date, target: date, days: list[date], closes: np.ndarray,
                opens: np.ndarray) -> str | None:
    """target 장 시가에 팔아야 하면 그 이유.

    closes·opens는 days에 맞춘 이 종목의 종가(빈 날은 채움)와 시가.
    """
    if sessions_between(bought, target) >= issues.LENGTH[plan["exit"]]:
        fixed = plan["exit"] in (issues.HOLD_5, issues.HOLD_20, issues.STOP)
        return issues.EXITS[plan["exit"]] if fixed else f"{issues.TREND_CAP}거래일이 지나 매도"
    if plan["exit"] in (issues.SMA, issues.MOMENTUM):
        broken = issues.trend_broken(closes[:, None], plan["exit"])[:, 0]
        if any(broken[n] for n, day in enumerate(days) if day >= bought):
            return issues.EXITS[plan["exit"]]
    if plan["exit"] == issues.STOP and bought in days:
        # 산 값은 그 장의 시가다 (대응표의 계산과 같게, 분할을 반영한 가격으로 본다)
        start = days.index(bought)
        if (closes[start:] < opens[start] * (1 - issues.STOP_LOSS)).any():
            return f"{issues.STOP_LOSS:.0%} 손절"
    return None


def _close_finished(session: Session, account: PaperAccount, state: dict[str, Any], owned: set[str]) -> None:
    """다 팔린 종목의 결과를 이슈별 기록에 더한다."""
    waiting = {o.instrument_id for o in pending_orders(session, account.id)}
    for instrument_id, plan in list(state["positions"].items()):
        if instrument_id in owned or instrument_id in waiting:
            continue
        del state["positions"][instrument_id]
        since = datetime.fromisoformat(plan["ordered_at"])
        orders = session.scalars(select(PaperOrder).where(
            PaperOrder.account_id == account.id, PaperOrder.instrument_id == instrument_id, PaperOrder.created_at >= since,
            PaperOrder.status.in_(PaperOrder.EXECUTED))).all()
        paid = sum((o.fill_price * o.filled_quantity + o.fee for o in orders if o.side == "buy"), Decimal(0))
        received = sum((o.fill_price * o.filled_quantity - o.fee - o.tax for o in orders if o.side == "sell"), Decimal(0))
        if paid <= 0:
            continue  # 사지 못한 주문
        gain = float(received / paid - 1)
        record = state["record"].setdefault(plan["signal"], {"trades": 0, "wins": 0, "total": 0.0})
        record.update(trades=record["trades"] + 1, wins=record["wins"] + int(gain > 0), total=round(record["total"] + gain, 6))
        state["closed"] = [{**{k: plan[k] for k in ("signal", "label", "exit_label")}, "instrument_id": instrument_id, "name": plan["name"],
                            "bought_on": min(o.price_date for o in orders).isoformat(), "reason": plan.get("selling"),
                            "sold_on": max(o.price_date for o in orders).isoformat(), "return": gain}, *state["closed"]][:MAX_HISTORY]


def run_issue_trade(session: Session, account: PaperAccount, costs: CostModel, synthetic_sources: tuple[str, ...], now: datetime,
                    *, commit: bool = True) -> dict[str, Any]:
    session.get(PaperAccount, account.id, with_for_update=True, populate_existing=True)
    source = account.data_source
    outcome: dict[str, Any] = {"account_id": str(account.id), "strategy": NAME, "plans": [], "orders": [], "run_at": now.isoformat()}
    state = {"positions": {}, "record": {}, "closed": [], "day_watch": {}, **allocation.part_state(account, NAME)}
    state = {**state, "positions": {i: dict(p) for i, p in state["positions"].items()},
             "record": {k: dict(r) for k, r in state["record"].items()}}

    def finish(**extra: Any) -> dict[str, Any]:
        allocation.save_part_state(account, NAME, {**state, "run_at": now.isoformat(), "note": extra.get("skipped")})
        if commit:
            session.commit()
        return outcome | extra

    apply_corporate_actions(session, account, synthetic_sources, now, commit=False)
    owned = {i for i, part in allocation.owners(session, account.id).items() if part == NAME}
    _close_finished(session, account, state, owned)
    share = allocation.share(account, NAME)
    playbook = issues.latest_playbook(session, source, now)
    if not owned and (playbook is None or share == 0):
        return finish(skipped="no issue playbook yet" if share else "no share")
    synthetic = source in synthetic_sources
    days, ids, panel = load_panel(session, source, start=now.astimezone(KST).date() - HISTORY, as_of=now, min_days=WARMUP + 1)
    if (now.astimezone(KST).date() - days[-1]).days > STALE_DAYS + 2:
        return finish(skipped=f"no fresh {source} prices")
    target = target_session(now)
    waiting = pending_orders(session, account.id)
    busy = {o.instrument_id for o in waiting}
    value = valuation(session, account, synthetic_sources, now)
    held = {p["instrument_id"]: p for p in value["positions"]}
    column, closes = {i: n for n, i in enumerate(ids)}, _fill(panel.close)

    def order(instrument_id: str, side: str, quantity: int) -> bool:
        try:
            placed, _ = place_order(
                session, OrderRequest(account.id, instrument_id, side, quantity, client_ref=CLIENT_REF, fill_timing="next_open"), costs,
                synthetic_sources, idempotency_key=f"issue:{account.id}:{target.isoformat()}:{instrument_id}:{side}", now=now, commit=False)
        except Conflict:
            return False  # 이 장에 이미 주문한 종목
        outcome["orders"].append({"instrument_id": instrument_id, "side": side, "quantity": quantity, "status": placed.status,
                                  "reject_reason": placed.reject_reason, "order_id": str(placed.id)})
        return placed.status == "pending"

    # 1. 팔 때가 된 종목
    for instrument_id in sorted(owned - busy):
        plan = state["positions"].setdefault(instrument_id, {
            "signal": "unknown", "label": "기록 없음", "exit": issues.HOLD_20, "exit_label": issues.EXITS[issues.HOLD_20], "grade": "trial",
            "name": held[instrument_id]["name"], "ordered_at": now.isoformat()})
        bought = session.scalar(select(PaperOrder.price_date).where(
            PaperOrder.account_id == account.id, PaperOrder.instrument_id == instrument_id, PaperOrder.client_ref == CLIENT_REF,
            PaperOrder.side == "buy", PaperOrder.status.in_(PaperOrder.EXECUTED)).order_by(PaperOrder.price_date.desc()).limit(1))
        plan["bought_on"] = bought.isoformat()
        reason = "이슈 몫을 없앰" if share == 0 else (
            should_sell(plan, bought, target, days, closes[:, column[instrument_id]],
                        panel.open[:, column[instrument_id]]) if instrument_id in column else None)
        if reason and order(instrument_id, "sell", held[instrument_id]["quantity"]):
            plan["selling"] = reason
    if playbook is None or share == 0:
        return finish(skipped="no issue playbook yet" if share else "no share")

    # 2. 새로 난 이슈 가운데 근거가 있는 것
    book = {e["signal"]: e for e in playbook.entries}
    eligible, large = universe(panel)
    market = "down" if issues.falling_market(panel, eligible)[-1] else "up"
    types = issues.stock_types(panel, eligible, large)[-1]

    def usable(e: dict[str, Any]) -> bool:
        return e["grade_now"] in issues.BUY_GRADES and e["size"] > 0 and e["works_in"][market]

    hits = find_issues(session, source, synthetic, now, target, synthetic_sources, days, ids, panel)
    names = instrument_names(session, hits)
    buys, watch = [], []
    for instrument_id, keys in hits.items():
        entries = [book[k] for k in keys if k in book]
        if any(e["grade_now"] == "avoid" for e in entries):
            continue
        if good := [e for e in entries if usable(e)]:
            best = max(good, key=lambda e: (e["grade_now"] == "confirmed", e["expected"]))
            # 같은 이슈라도 종목 유형과 장세에 따라 파는 방법이 다르다. 맞지 않는 유형은 사지 않는다
            fitted = issues.context_exit(best, issues.TYPES[types[column[instrument_id]]], market)
            if fitted is not None:
                best = best | {"exit_now": fitted[0], "exit_now_label": issues.EXITS[fitted[0]], "basis": fitted[1]}
                (watch if fitted[0] == issues.DAY else buys).append((best, instrument_id))
    rank = lambda item: (item[0]["grade_now"] != "confirmed", -item[0]["expected"], item[1])  # noqa: E731
    # 당일형 이슈는 그 장의 단타가 먼저 본다. 지난 날의 목록은 버린다
    state["day_watch"] = {day: found for day, found in state["day_watch"].items() if day >= now.astimezone(KST).date().isoformat()}
    known = state["day_watch"].get(target.isoformat(), [])
    state["day_watch"][target.isoformat()] = [*known, *(i for _, i in sorted(watch, key=rank) if i not in known)]

    slots = allocation.rules_of(account, NAME)["slots"]
    total = max(value["equity"] - account.reserved_cash, Decimal(0))
    buying = {o.instrument_id: o.quantity * (o.reference_price or 0) for o in waiting if o.side == "buy" and o.client_ref == CLIENT_REF}
    used = sum((held[i]["market_value"] for i in owned), Decimal(0)) + sum(buying.values(), Decimal(0))
    committed = sum((o.quantity * (o.reference_price or 0) for o in waiting if o.side == "buy"), Decimal(0))
    room = min(total * share - used, account.cash - account.reserved_cash - committed)
    left = slots - len(owned | buying.keys())
    for entry, instrument_id in sorted(buys, key=rank):
        if left <= 0 or instrument_id in held or instrument_id in busy:
            continue
        close = Decimal(str(panel.close[-1, column[instrument_id]]))
        price = close * (1 + order_slippage(session, instrument_id, close, costs)) * (1 + CostModel.rate(costs.commission_bps))
        size = (1 if entry["grade_now"] == "confirmed" else TRIAL_SIZE) * Decimal(str(entry["size"]))
        budget = min(total * share / slots * size, room)
        quantity = int((budget / price).to_integral_value(ROUND_DOWN))
        if quantity < 1 or not order(instrument_id, "buy", quantity):
            continue
        room, left = room - quantity * price, left - 1
        state["positions"][instrument_id] = {
            "signal": entry["signal"], "label": entry["label"], "exit": entry["exit_now"],
            "exit_label": entry["exit_now_label"], "basis": entry["basis"], "grade": entry["grade_now"], "name": names.get(instrument_id),
            "ordered_at": now.isoformat(), "for_session": target.isoformat()}
    state |= {"target": target.isoformat(), "playbook": str(playbook.id), "found": len(hits),
              "market": market, "usable": sum(usable(e) for e in playbook.entries),
              "paused": [{"signal": e["signal"], "label": e["label"]} for e in playbook.entries if e["change"] == "paused"]}
    return finish()


def day_priority(account: PaperAccount, day: date) -> list[str]:
    """그날 단타가 먼저 볼 종목 (당일 매도가 가장 나았던 이슈가 난 종목)."""
    return allocation.part_state(account, NAME).get("day_watch", {}).get(day.isoformat(), []) if account.strategy == allocation.NAME else []


def playbook_id(account: PaperAccount) -> uuid.UUID | None:
    found = allocation.part_state(account, NAME).get("playbook")
    return uuid.UUID(found) if found else None
