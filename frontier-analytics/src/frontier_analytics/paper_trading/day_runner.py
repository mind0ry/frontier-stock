"""단타 계좌 실행과 과거 검증. 분봉이 들어올 때마다 그날을 처음부터 다시 계산해 새로 생긴 체결만 계좌에 적는다.

계산(day_trade.simulate_day)은 뒤에 분봉이 붙어도 앞의 결과가 같으므로 여러 번 돌려도 같은 체결이 두 번 적히지 않는다.
분봉이 뒤늦게 끼어들어 이미 지나간 시각에 새 매수가 생기면 적지 않는다(그때는 몰랐던 값이다).
장이 끝났는데 계좌에 남은 보유가 있으면 마지막 값에 정리한다. 실제 주문은 내지 않는다.
"""

import hashlib
import uuid
from collections.abc import Collection
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from frontier_analytics.backtest.engine import CostModel
from frontier_analytics.errors import DomainError
from frontier_analytics.instruments.calendar import is_session
from frontier_analytics.instruments.models import Instrument
from frontier_analytics.instruments.service import instrument_names
from frontier_analytics.paper_trading import day_lesson
from frontier_analytics.paper_trading.allocation import open_day_trades, part_state, rules_of, save_part_state, share, uses
from frontier_analytics.paper_trading.day_trade import (
    CLIENT_REF, HALTS, NAME, PERCENT, REASONS, DayResult, DayTrade, Fill, Minute, label, simulate_day,
)
from frontier_analytics.paper_trading.models import PaperAccount, PaperOrder, PaperPosition
from frontier_analytics.paper_trading.service import pending_orders, positions, valuation
from frontier_analytics.storage.market_data import DailyBarRecord
from frontier_analytics.storage.minute_bars import MinuteBarRecord, load_day, stored_days

KST = ZoneInfo("Asia/Seoul")
# 이 시각이 지나면 그날 분봉이 더 오지 않는 것으로 본다 (정규장 15:30 마감 뒤 여유)
DAY_END = time(15, 40)
# 관심 종목은 장 시작 전 이 시각까지 알 수 있었던 일봉으로 정한다
WATCH_AS_OF = time(8, 50)
TURNOVER_DAYS = 5
# 호가 한 칸이 가격의 0.5%를 넘는 싼 주식은 보지 않는다
MIN_PRICE = 1000
# 하루에 거슬러 배우는 날 수
BACKFILL_DAYS = 10
DOWNTREND_SIZE = Decimal("0.5")
# 단타 한 종목에 넣는 돈의 절대 상한: 계좌 전체의 3% (사용자 결정). 하한가(-30%)를 그대로 맞아도 계좌의 1% 안에서 끝난다
ACCOUNT_POSITION_MAX = Decimal("3")
# 검증 결과를 믿기에 모자란 날 수
FEW_DAYS = 60


def watchlist(session: Session, daily_source: str, day: date, size: int, exclude: Collection[str] = ()) -> list[str]:
    """그날 볼 종목: 장 시작 전에 알 수 있었던 최근 5거래일 거래대금이 큰 국내 보통주(exclude 제외). 언제 불러도 같은 답이다."""
    as_of = datetime.combine(day, WATCH_AS_OF, KST)
    known = (DailyBarRecord.source == daily_source, DailyBarRecord.adjusted.is_(False), DailyBarRecord.trade_date < day,
             DailyBarRecord.available_at <= as_of)
    days = list(session.scalars(select(DailyBarRecord.trade_date).where(*known).group_by(DailyBarRecord.trade_date)
                                .order_by(DailyBarRecord.trade_date.desc()).limit(TURNOVER_DAYS)))
    if not days:
        return []
    turnover = func.sum(DailyBarRecord.close * DailyBarRecord.volume)
    return list(session.scalars(
        select(DailyBarRecord.instrument_id).join(Instrument, Instrument.instrument_id == DailyBarRecord.instrument_id)
        .where(*known, DailyBarRecord.trade_date >= days[-1], Instrument.asset_type == "stock", Instrument.exchange.in_(("XKRX", "XKOS")),
               Instrument.symbol.endswith("0"), ~Instrument.name.contains("스팩"), Instrument.instrument_id.not_in(list(exclude)))
        .group_by(DailyBarRecord.instrument_id)
        # 마지막 날에도 거래됐고 너무 싸지 않은 종목만
        .having(func.max(DailyBarRecord.trade_date) == days[0], func.min(DailyBarRecord.close) >= MIN_PRICE)
        .order_by(turnover.desc(), DailyBarRecord.instrument_id).limit(size)))


def trades_with(account: PaperAccount, minute_source: str) -> bool:
    """이 1분봉 출처로 단타를 하는 계좌인지."""
    return uses(account, NAME) and rules_of(account, NAME).get("minute_source") == minute_source


def taken(session: Session, account: PaperAccount) -> set[str]:
    """단타가 건드리지 않을 종목: 다른 투자방식이 들고 있거나 주문해 둔 것."""
    held = {p.instrument_id for p in positions(session, account.id)} - open_day_trades(session, account.id).keys()
    return held | {o.instrument_id for o in pending_orders(session, account.id)}


def todays_watch(session: Session, account: PaperAccount, day: date, size: int) -> list[str]:
    """오늘 볼 종목: 당일 매도가 나았던 이슈가 난 종목을 절반까지 먼저 넣고 나머지는 거래대금 순."""
    from frontier_analytics.paper_trading.issue_trade import day_priority

    busy = taken(session, account)
    first = [i for i in day_priority(account, day) if i not in busy][: size // 2]
    return first + watchlist(session, account.data_source, day, size - len(first), {*busy, *first})


def day_budget(session: Session, account: PaperAccount, synthetic_sources: tuple[str, ...], now: datetime) -> Decimal:
    """오늘 단타에 쓸 돈: 계좌의 자기 몫과 남은 현금(출금 예정, 대기 중인 매수에 쓸 돈을 뺀 것) 가운데 작은 쪽."""
    waiting = pending_orders(session, account.id)
    committed = sum(((1 if o.side == "buy" else -1) * o.quantity * (o.reference_price or 0) for o in waiting), Decimal(0))
    reserved = account.reserved_cash or Decimal(0)
    free = account.cash - reserved - max(committed, Decimal(0))
    total = valuation(session, account, synthetic_sources, now)["equity"] - reserved
    return max(min(free, total * share(account, NAME)), Decimal(0))


def collect_targets(session: Session, accounts: list[PaperAccount], minute_source: str, default_daily: str, day: date) -> list[str]:
    """오늘 1분봉을 받을 종목: 이 출처를 쓰는 단타 계좌들이 보는 종목과 들고 있는 종목.

    계좌가 없으면 기본 규칙의 관심 종목을 받아 검증용으로 쌓아 둔다.
    """
    own = [a for a in accounts if trades_with(a, minute_source)]
    if not own:
        return watchlist(session, default_daily, day, DayTrade().watch)
    targets: set[str] = set()
    for account in own:
        state = part_state(account, NAME)
        # 오늘 이미 정한 목록이 있으면 그대로 쓴다
        targets.update(state["watch"] if state.get("day") == day.isoformat()
                       else todays_watch(session, account, day, rules_of(account, NAME)["watch"]))
        targets.update(open_day_trades(session, account.id))
    return sorted(targets)


def minutes_of(rows: dict[str, list[MinuteBarRecord]]) -> dict[str, list[Minute]]:
    def convert(row: MinuteBarRecord) -> Minute:
        local = row.bar_time.astimezone(KST)
        return Minute(local.hour * 60 + local.minute, row.open, row.high, row.low, row.close, row.volume)

    return {instrument_id: [convert(row) for row in bars] for instrument_id, bars in rows.items()}


def month_block(pnl: Decimal, base: Decimal, rules: DayTrade) -> str | None:
    """이번 달 손익이 이번 달 처음의 자본에서 한도만큼 줄었으면 그 달은 새로 사지 않는다."""
    return "monthly_loss" if pnl < 0 and pnl <= -base * rules.monthly_loss / PERCENT else None


def _key(account_id: uuid.UUID, day: date, instrument_id: str, side: str) -> str:
    return f"day:{account_id}:{day.isoformat()}:{instrument_id}:{side}"


def _record(session: Session, account: PaperAccount, fill: Fill, day: date, source: str) -> bool:
    """체결 하나를 계좌에 적는다. 현금이나 보유가 모자라면 적지 않는다."""
    position = session.get(PaperPosition, (account.id, fill.instrument_id), with_for_update=True)
    gross = fill.price * fill.quantity
    if fill.side == "buy":
        if gross + fill.fee > account.cash - (account.reserved_cash or 0):
            return False
        account.cash -= gross + fill.fee
        if position is None:
            position = PaperPosition(account_id=account.id, instrument_id=fill.instrument_id, quantity=0, avg_price=Decimal(0))
            session.add(position)
        position.avg_price = (position.avg_price * position.quantity + gross + fill.fee) / (position.quantity + fill.quantity)
        position.quantity += fill.quantity
    else:
        if position is None or position.quantity < fill.quantity:
            return False
        account.cash += gross - fill.fee - fill.tax
        position.quantity -= fill.quantity
    key = _key(account.id, day, fill.instrument_id, fill.side)
    at = datetime.combine(day, time(fill.minute // 60, fill.minute % 60), KST)
    session.add(PaperOrder(
        id=uuid.uuid4(), account_id=account.id, instrument_id=fill.instrument_id, side=fill.side, quantity=fill.quantity,
        filled_quantity=fill.quantity, status="filled", fill_timing="intraday", reference_date=day, fill_price=fill.price, fee=fill.fee,
        tax=fill.tax, price_date=day, price_source=source, idempotency_key=key, request_hash=hashlib.sha256(key.encode()).hexdigest(),
        client_ref=f"{CLIENT_REF}:{fill.reason}", created_at=at))
    return True


def _sweep(session: Session, account: PaperAccount, day: date, source: str, costs: CostModel, last_minute: int) -> int:
    """장이 끝났는데 남은 단타 보유를 마지막 분봉 값에 판다 (계산과 기록이 어긋났을 때의 안전장치). 다른 투자방식의 보유는 두고 간다."""
    start = datetime.combine(day, time(0), KST)
    sold = 0
    for instrument_id, quantity in open_day_trades(session, account.id).items():
        if session.scalar(select(PaperOrder.id).where(PaperOrder.idempotency_key == _key(account.id, day, instrument_id, "sell"))):
            continue
        position = session.get(PaperPosition, (account.id, instrument_id))
        close = session.scalar(
            select(MinuteBarRecord.close).where(MinuteBarRecord.instrument_id == instrument_id, MinuteBarRecord.source == source,
                                                MinuteBarRecord.bar_time >= start, MinuteBarRecord.bar_time < start + timedelta(days=1))
            .order_by(MinuteBarRecord.bar_time.desc()).limit(1)) or position.avg_price
        gross = close * quantity
        fill = Fill(instrument_id, "sell", quantity, close, gross * CostModel.rate(costs.commission_bps),
                    gross * CostModel.rate(costs.sell_tax_bps), last_minute, "end_of_data")
        sold += _record(session, account, fill, day, source)
    return sold


def _run_day(session: Session, account: PaperAccount, rules: DayTrade, costs: CostModel, day: date, now: datetime,
             final: bool, synthetic_sources: tuple[str, ...]) -> dict[str, Any]:
    state = part_state(account, NAME)
    lesson = dict(state.get("lesson") or {})
    if state.get("day") != day.isoformat():
        # 하루의 시작: 쓸 수 있는 돈과 볼 종목을 정해 그날은 바꾸지 않는다
        from frontier_analytics.paper_trading.market_pick import market_trend

        trend = market_trend(session, account.data_source, now)
        # 큰 흐름이 하락이면 사고파는 금액과 잃을 수 있는 돈을 모두 절반으로 줄인다
        # 어제까지 배운 규칙과 금액 배수를 오늘 하루 쓴다
        plan = day_lesson.decide(lesson, state.get("variant"))
        equity = (day_budget(session, account, synthetic_sources, now) * (DOWNTREND_SIZE if trend == "bear" else 1)
                  * Decimal(str(plan["size"])))
        total = valuation(session, account, synthetic_sources, now)["equity"] - (account.reserved_cash or 0)
        position_cap = max(total, Decimal(0)) * ACCOUNT_POSITION_MAX / PERCENT
        month = day.isoformat()[:7]
        same = state.get("month") == month
        # 배우는 동안 금액이 작게 시작했다가 커질 수 있으므로 그달에 쓴 가장 큰 자본을 기준으로 삼는다
        base = max(Decimal(state["month_base"]), equity) if same else equity
        month_pnl = Decimal(state["month_pnl"]) + Decimal(state["pnl"]) if same else Decimal(0)
        state = {"day": day.isoformat(), "equity": str(equity), "position_cap": str(position_cap), "month": month,
                 "month_base": str(base), "month_pnl": str(month_pnl),
                 "blocked": month_block(month_pnl, base, rules), "market_trend": trend,
                 "variant": plan["variant"], "plan": plan, "lesson": lesson,
                 "watch": todays_watch(session, account, day, rules.watch), "processed_until": None}
    equity = Decimal(state["equity"])
    base_rules, rules = rules, day_lesson.apply(rules, state["variant"])
    bars = minutes_of(load_day(session, rules.minute_source, day, as_of=now, instrument_ids=state["watch"]))
    result = simulate_day(bars, equity, rules, costs, final=final, blocked=state["blocked"],
                          position_cap=Decimal(state["position_cap"]))

    done = set(session.scalars(select(PaperOrder.idempotency_key).where(
        PaperOrder.account_id == account.id, PaperOrder.reference_date == day, PaperOrder.client_ref.startswith(CLIENT_REF))))
    seen, recorded, late = state["processed_until"], 0, 0
    for fill in result.fills:
        if _key(account.id, day, fill.instrument_id, fill.side) in done:
            continue
        if fill.side == "buy" and seen is not None and fill.minute <= seen:
            late += 1
            continue
        recorded += _record(session, account, fill, day, rules.minute_source)
    if final and result.last_minute is not None:
        recorded += _sweep(session, account, day, rules.minute_source, costs, result.last_minute)
    session.flush()
    state |= _summary(session, account, day, result, rules, now, final, equity, state["position_cap"])
    if final:
        state["lesson"] = _study(session, account, base_rules, costs, day, bars, lesson)
        state["ranking"] = day_lesson.table(state["lesson"])
    if late:
        state["late_signals"] = state.get("late_signals", 0) + late
    save_part_state(account, NAME, state)
    return {"day": day.isoformat(), "recorded": recorded, "halted": result.halted, "final": final}


def _study(session: Session, account: PaperAccount, rules: DayTrade, costs: CostModel, day: date, bars: dict[str, list[Minute]],
           lesson: dict[str, dict[str, float]]) -> dict[str, dict[str, float]]:
    """오늘의 분봉으로 모든 규칙을 돌려 기록한다. 계좌를 만들기 전에 쌓아 둔 날도 BACKFILL_DAYS일씩 채운다."""
    lesson = dict(lesson)
    if bars:
        lesson[day.isoformat()] = day_lesson.practice(bars, rules, costs)
    missing = [d for d in stored_days(session, rules.minute_source, end=day - timedelta(days=1)) if d.isoformat() not in lesson]
    for earlier in missing[-BACKFILL_DAYS:]:
        watch = watchlist(session, account.data_source, earlier, rules.watch)
        old = minutes_of(load_day(session, rules.minute_source, earlier, instrument_ids=watch)) if watch else {}
        lesson[earlier.isoformat()] = day_lesson.practice(old, rules, costs) if old else {}
    return {key: lesson[key] for key in sorted(lesson)[-day_lesson.KEEP_DAYS:]}


def _summary(session: Session, account: PaperAccount, day: date, result: DayResult, rules: DayTrade, now: datetime, final: bool,
             equity: Decimal, account_cap: str) -> dict[str, Any]:
    """화면과 알림에 쓰는 그날의 요약. 체결은 계좌에 실제로 적힌 것만 센다."""
    orders = list(session.scalars(select(PaperOrder).where(
        PaperOrder.account_id == account.id, PaperOrder.reference_date == day, PaperOrder.client_ref.startswith(CLIENT_REF))
        .order_by(PaperOrder.created_at, PaperOrder.side)))
    names = instrument_names(session, {o.instrument_id for o in orders})
    plans = {f.instrument_id: f for f in result.fills if f.side == "buy"}
    cost: dict[str, Decimal] = {}
    trades, open_now = [], []
    for order in orders:
        gross = order.fill_price * order.filled_quantity
        when = order.created_at.astimezone(KST).strftime("%H:%M")
        if order.side == "buy":
            cost[order.instrument_id] = gross + order.fee
            plan = plans.get(order.instrument_id)
            open_now.append({"instrument_id": order.instrument_id, "name": names.get(order.instrument_id),
                             "quantity": order.filled_quantity,
                             "entry": str(order.fill_price), "at": when, "stop": str(plan.stop) if plan else None,
                             "target": str(plan.target) if plan else None})
        elif order.instrument_id in cost:
            open_now = [p for p in open_now if p["instrument_id"] != order.instrument_id]
            bought = next(o for o in orders if o.instrument_id == order.instrument_id and o.side == "buy")
            reason = order.client_ref.rpartition(":")[2]
            trades.append({"instrument_id": order.instrument_id, "name": names.get(order.instrument_id), "quantity": order.filled_quantity,
                           "bought_at": bought.created_at.astimezone(KST).strftime("%H:%M"), "sold_at": when,
                           "entry": str(bought.fill_price), "exit": str(order.fill_price), "reason": reason,
                           "reason_label": REASONS.get(reason, reason),
                           "pnl": str(gross - order.fee - order.tax - cost.pop(order.instrument_id))})
    pnl = sum((Decimal(t["pnl"]) for t in trades), Decimal(0))
    return {
        "processed_until": result.last_minute, "last_bar": label(result.last_minute) if result.last_minute is not None else None,
        "final": final, "halted": result.halted, "halted_label": HALTS.get(result.halted) if result.halted else None,
        "weak_market": result.weak_market,
        "market_change": None if result.market_change is None else str(round(result.market_change, 2)),
        "watched": result.watched, "signals": result.signals, "trades": trades, "open": open_now, "pnl": str(pnl),
        "wins": sum(Decimal(t["pnl"]) > 0 for t in trades), "run_at": now.isoformat(), "rules": rules.params,
        # 오늘 적용되는 한도를 금액으로 (화면 설명용)
        "limits": {"per_trade": str(equity * rules.risk_per_trade / PERCENT), "per_day": str(equity * rules.daily_loss / PERCENT),
                   "per_position": str(min(equity * rules.max_position / PERCENT, Decimal(account_cap)))},
    }


def run_day_trade(session: Session, account: PaperAccount, costs: CostModel, synthetic_sources: tuple[str, ...], now: datetime,
                  *, commit: bool = True) -> dict[str, Any]:
    """오늘(과 마무리하지 못한 지난 날)을 지금까지 들어온 분봉으로 계산해 새 체결을 적는다."""
    session.get(PaperAccount, account.id, with_for_update=True, populate_existing=True)
    rules = DayTrade(**rules_of(account, NAME))
    if rules.minute_source in synthetic_sources and not account.allow_synthetic:
        raise DomainError("account does not allow synthetic prices")
    outcome: dict[str, Any] = {"account_id": str(account.id), "strategy": NAME, "plans": [], "orders": [], "run_at": now.isoformat()}
    local = now.astimezone(KST)
    runs = []
    before = part_state(account, NAME)
    previous, today = before.get("day"), local.date().isoformat()
    if previous and previous < today and not before.get("final"):
        runs.append(_run_day(session, account, rules, costs, date.fromisoformat(previous), now, True, synthetic_sources))
    # 단타 몫을 0으로 바꿔도 이미 시작한 오늘은 끝까지 돌려 보유를 정리한다
    if is_session("XKRX", local.date()) and (share(account, NAME) > 0 or previous == today):
        runs.append(_run_day(session, account, rules, costs, local.date(), now, local.time() >= DAY_END, synthetic_sources))
    if commit:
        session.commit()
    return outcome | ({"days": runs} if runs else {"skipped": "nothing to trade today"})


def run_backtest(session: Session, minute_source: str, daily_source: str, rules: DayTrade, initial_cash: Decimal, costs: CostModel,
                 start: date | None = None, end: date | None = None) -> dict[str, Any]:
    """저장된 분봉으로 단타 규칙을 하루씩 돌려 본다. 모의 계좌와 같은 계산, 같은 한도를 쓴다."""
    equity = peak = initial_cash
    month, month_equity = "", initial_cash
    curve, trades, reasons, halts = [], [], {}, {}
    worst, drawdown = Decimal(0), Decimal(0)
    days = stored_days(session, minute_source, start, end)
    for day in days:
        if day.isoformat()[:7] != month:
            month, month_equity = day.isoformat()[:7], equity
        watch = watchlist(session, daily_source, day, rules.watch)
        bars = minutes_of(load_day(session, minute_source, day, instrument_ids=watch)) if watch else {}
        result = simulate_day(bars, equity, rules, costs, final=True, blocked=month_block(equity - month_equity, month_equity, rules),
                              position_cap=equity * ACCOUNT_POSITION_MAX / PERCENT)
        change = result.pnl / equity if equity > 0 else Decimal(0)
        equity += result.pnl
        peak = max(peak, equity)
        worst, drawdown = min(worst, change), min(drawdown, equity / peak - 1)
        trades += result.trades
        for fill in result.fills:
            if fill.side == "sell":
                reasons[fill.reason] = reasons.get(fill.reason, 0) + 1
        if result.halted:
            halts[result.halted] = halts.get(result.halted, 0) + 1
        curve.append({"date": day.isoformat(), "equity": str(equity.quantize(Decimal(1))), "trades": len(result.trades)})
    wins = [t for t in trades if t > 0]
    losses = [t for t in trades if t <= 0]
    return {
        "minute_source": minute_source, "daily_source": daily_source, "rules": rules.params, "initial_cash": str(initial_cash),
        "start": days[0].isoformat() if days else None, "end": days[-1].isoformat() if days else None, "days": len(days),
        "trades": len(trades), "win_rate": str(Decimal(len(wins)) / len(trades)) if trades else None,
        "average_win": str(sum(wins, Decimal(0)) / len(wins)) if wins else None,
        "average_loss": str(sum(losses, Decimal(0)) / len(losses)) if losses else None,
        "return": str(equity / initial_cash - 1), "worst_day": str(worst), "max_drawdown": str(drawdown),
        "exits": {key: {"label": REASONS[key], "count": count} for key, count in sorted(reasons.items())},
        "halts": {key: {"label": HALTS[key], "count": count} for key, count in sorted(halts.items())},
        # 날이 적으면 우연과 구분할 수 없다
        "enough": len(days) >= FEW_DAYS, "curve": curve[-250:],
    }
