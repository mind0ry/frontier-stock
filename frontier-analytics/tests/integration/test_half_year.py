"""반년 모의 운영 시험: 거래정지·분할·상장폐지·급등락이 있는 가짜 시장에서 전 종목 규칙 계좌를 매일 돌리며 입출금을 섞고, 날마다 돈이 맞는지 검사한다.

기능 하나씩의 시험으로는 보이지 않는, 기능끼리 맞물릴 때의 오류를 찾기 위한 것이다 (실제 PostgreSQL 필요).
"""

import uuid
from collections import Counter
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal

import numpy as np
import pytest
from sqlalchemy import func, select, text

from frontier_analytics.collectors.market import published_at
from frontier_analytics.db import session_factory
from frontier_analytics.instruments.calendar import is_session
from frontier_analytics.paper_trading.corporate_actions import PaperCorporateAction
from frontier_analytics.paper_trading.models import PaperAccount, PaperOrder, PaperPosition
from frontier_analytics.paper_trading.reserve import deposit, set_reserve, withdraw
from frontier_analytics.paper_trading.selections import PaperSelection
from frontier_analytics.paper_trading.service import PAPER_COSTS, valuation
from frontier_analytics.paper_trading.snapshots import PaperEquitySnapshot, take_snapshots
from frontier_analytics.paper_trading.strategy_runner import run_strategy
from frontier_analytics.pattern_research.service import KST
from frontier_analytics.providers.data_go_kr import SOURCE

STOCKS, WARMUP_DAYS, LIVE_DAYS = 45, 275, 125
START_CASH = Decimal(30_000_000)


def _id(n):
    return f"XKRX:{(n + 1) * 10:06}"


def _evening(day):
    return datetime.combine(published_at(day).astimezone(KST).date(), time(20), KST).astimezone(timezone.utc)


def _build(engine, seed):
    """시장을 만들어 저장하고 거래일 목록을 돌려준다."""
    rng = np.random.default_rng(seed)
    days, day = [], date(2023, 1, 2)
    while len(days) < WARMUP_DAYS + LIVE_DAYS:
        if is_session("XKRX", day):
            days.append(day)
        day += timedelta(days=1)
    moves = rng.normal(0.0002, 0.02, (len(days), STOCKS)) + (rng.random((len(days), STOCKS)) < 0.01) * rng.choice([-0.15, 0.15], (len(days), STOCKS))
    close = 20_000 * np.exp(np.cumsum(moves, axis=0))
    opens = close * np.exp(rng.normal(0, 0.005, close.shape))
    traded = np.ones(close.shape, bool)
    for n in range(12):  # 며칠에서 몇 주의 거래정지
        start = rng.integers(WARMUP_DAYS, len(days) - 5)
        traded[start:start + rng.integers(1, 25), rng.integers(0, 20)] = False
    for n in (3, 11):  # 상장폐지
        traded[rng.integers(WARMUP_DAYS + 20, len(days) - 20):, n] = False
    splits = []
    for n in (0, 5, 8):  # 5:1 분할: 기준일부터 가격은 1/5, 거래량은 5배
        at = int(rng.integers(WARMUP_DAYS + 10, len(days) - 10))
        close[at:, n] /= 5
        opens[at:, n] /= 5
        splits.append({"i": _id(n), "d": days[at], "s": SOURCE})
    rows = [{"i": _id(n), "d": d, "o": round(float(opens[t, n]), 2), "c": round(float(close[t, n]), 2),
             "h": round(float(max(opens[t, n], close[t, n]) * 1.01), 2), "l": round(float(min(opens[t, n], close[t, n]) * 0.99), 2),
             "v": int(rng.integers(500_000, 900_000) * (STOCKS - n)), "s": SOURCE, "a": published_at(d)}
            for t, d in enumerate(days) for n in range(STOCKS) if traded[t, n]]
    with engine.begin() as conn:
        conn.execute(text("INSERT INTO instruments (instrument_id, exchange, symbol, name, currency, asset_type, is_active, external_ids, source) "
                          "VALUES (:i, 'XKRX', :c, :i, 'KRW', 'stock', true, '{}', :s)"),
                     [{"i": _id(n), "c": _id(n)[5:], "s": SOURCE} for n in range(STOCKS)])
        conn.execute(text("INSERT INTO daily_bars (instrument_id, trade_date, open, high, low, close, volume, currency, adjusted, source, available_at, "
                          "observed_at, revision) VALUES (:i, :d, :o, :h, :l, :c, :v, 'KRW', false, :s, :a, now(), 1)"), rows)
        conn.execute(text("INSERT INTO price_adjustments (instrument_id, source, ex_date, ratio, uncertainty) VALUES (:i, :s, :d, 0.2, 0)"), splits)
    return days


@pytest.mark.parametrize("seed", [2, 3])
def test_half_year_of_daily_operation_keeps_the_books_straight(client, migrated_db, seed):
    days = _build(migrated_db, seed)
    rng = np.random.default_rng(seed + 100)
    created = client.post("/api/v1/paper/accounts", json={
        "name": f"반년 {seed}", "currency": "KRW", "initial_cash": str(START_CASH), "strategy": "market_pick", "strategy_params": {"size": 8}})
    account_id = uuid.UUID(created.json()["id"])
    growth, last_value, net_in, months = 1.0, float(START_CASH), Decimal(0), set()
    ready, short_days, seen = True, 0, Counter()
    for t in range(WARMUP_DAYS, len(days)):
        now = _evening(days[t])
        with session_factory()() as session:
            outcome = run_strategy(session, account_id, PAPER_COSTS, (), now)
            if "selection" in outcome:
                assert days[t].strftime("%Y-%m") not in months, "한 달에 두 번 바꿨다"
                months.add(days[t].strftime("%Y-%m"))
                assert outcome["selection"]["picked"], f"{days[t]} 고른 종목이 없다"
            seen["교체 미룸"] += outcome.get("skipped", "").startswith("waiting")
            seen["출금용 매도"] += len(outcome.get("reserve_orders", []))
            take_snapshots(session, (), now)
        with session_factory()() as session:
            account = session.get(PaperAccount, account_id)
            value = valuation(session, account, (), now)
            assert account.cash >= 0 and account.reserved_cash >= 0
            assert value["equity"] == account.cash + value["market_value"]
            assert (session.scalar(select(func.min(PaperPosition.quantity)).where(PaperPosition.account_id == account_id)) or 0) >= 0
            assert all(p["quantity"] > 0 and p["avg_price"] > 0 for p in value["positions"])
            # 입출금 없이 움직인 하루 수익률을 따로 이어 곱한 값과 계좌가 말하는 수익률이 같아야 한다
            daily = float(value["equity"]) / last_value
            # 8종목으로 나눠 담았으므로 분할을 잘못 반영하지 않는 한 하루에 이만큼 움직일 수 없다
            assert abs(daily - 1) < 0.08, f"{days[t]} 하루 {daily - 1:+.1%}"
            growth *= daily
            # 출금 예정 금액은 매수에 쓰지 않으므로, 한번 채워지면 새로 정하기 전에는 다시 모자라지 않는다
            assert not (ready and account.cash < account.reserved_cash), f"{days[t]} 잡아 둔 돈을 썼다"
            ready = account.cash >= account.reserved_cash
            short_days = 0 if ready else short_days + 1
            assert short_days <= 15, f"{days[t]} 출금할 현금을 {short_days}일째 마련하지 못했다"
            assert float(value["return"]) == pytest.approx(growth - 1, abs=1e-6)
            assert account.withdrawn == -net_in
            last_value, cash, reserved = float(value["equity"]), account.cash, account.reserved_cash
        with session_factory()() as session:
            action = rng.random()
            # 문제가 생기기 쉬운 때를 일부러 고른다: 종목을 바꾸기 전날 저녁(짝수 달)과, 바꾸는 주문을 낸 직후(첫 매수와 홀수 달)
            eve = t + 1 < len(days) and days[t + 1].month != days[t].month and days[t].month % 2 == 0
            just_changed = "selection" in outcome and (len(months) == 1 or days[t].month % 2 == 1)
            if eve or just_changed or action < 0.06:
                share = 0.5 if eve else min(0.3, float(cash) / last_value * 0.9) if just_changed else rng.uniform(0.02, 0.5)
                amount = Decimal(int(last_value * share))
                seen["교체 전날 예약"] += eve
                seen["교체 직후 예약"] += just_changed
                seen["출금용 매도"] += len(set_reserve(session, account_id, amount, None, PAPER_COSTS, (), now)[1])
                ready = cash >= amount
            elif action < 0.08:
                set_reserve(session, account_id, Decimal(0), None, PAPER_COSTS, (), now)
            elif action < 0.11:
                amount = Decimal(int(rng.integers(100_000, 5_000_000)))
                deposit(session, account_id, amount, None, (), f"d{seed}-{t}", now)
                net_in += amount
                last_value += float(amount)
                seen["입금"] += 1
            elif reserved > 0 and cash >= reserved and action > 0.7:
                withdraw(session, account_id, None, None, (), f"w{seed}-{t}", now)
                net_in -= reserved
                last_value -= float(reserved)
                seen["출금"] += 1
    with session_factory()() as session:
        # 달마다 빠짐없이 바꿨고, 이력과 주문 기록이 남아 있다
        assert months == {d.strftime("%Y-%m") for d in days[WARMUP_DAYS:]}
        assert session.scalar(select(func.count()).select_from(PaperSelection)) == len(months)
        assert session.scalar(select(func.count()).select_from(PaperEquitySnapshot)) >= LIVE_DAYS - 1
        stale = session.scalars(select(PaperOrder).where(PaperOrder.status == "pending", PaperOrder.created_at < now - timedelta(days=20))).all()
        assert stale == []
        seen["분할"] = session.scalar(select(func.count()).select_from(PaperCorporateAction))
    # 시험이 실제로 여러 상황을 겪었는지 확인한다
    assert all(seen[name] for name in ("출금용 매도", "입금", "출금", "교체 전날 예약", "교체 직후 예약", "교체 미룸")), seen
    print(seed, dict(seen))
    history = client.get(f"/api/v1/paper/accounts/{account_id}/equity").json()
    assert history["metrics"]["return_since_first_snapshot"] == pytest.approx(
        float(history["points"][-1]["adjusted_equity"]) / float(history["points"][0]["adjusted_equity"]) - 1, abs=1e-5)
    assert client.get(f"/api/v1/paper/accounts/{account_id}/selections").status_code == 200


@pytest.mark.parametrize("rules", [
    {"size": 8}, {"size": 8, "avoid": []}, {"size": 6, "avoid": ["volatile", "week_losers"], "avoid_days": 5},
    {"size": 8, "prefer": ["quarter_winners"]}, {"size": 8, "avoid": ["jump_up"], "prefer": ["calm", "half_year_winners"]},
    {"size": 8, "avoid": [], "prefer": ["calm", "quarter_winners", "year_winners", "week_winners"]},
])
def test_fast_backtest_picks_the_same_stocks_as_the_paper_account(client, migrated_db, rules):
    """빠른 과거 검증(pick_backtest)과 모의 계좌(market_pick.pick)는 따로 짠 계산이다. 같은 날 같은 종목을 같은 순서로 골라야 한다."""
    from frontier_analytics.paper_trading.market_pick import MarketPick, pick
    from frontier_analytics.paper_trading.pick_backtest import prepare, rebalance_rows, select_stocks

    days = _build(migrated_db, 7)
    chosen = MarketPick(**rules)
    with session_factory()() as session:
        market = prepare(session, SOURCE, False, ())
        ids = sorted(_id(n) for n in range(STOCKS))
        for row in rebalance_rows(days, WARMUP_DAYS)[:4]:
            live = pick(session, SOURCE, False, chosen, _evening(days[row]))
            assert live["trade_date"] == days[row]
            assert [ids[n] for n in select_stocks(market, chosen, row)] == live["ranked"][:chosen.size], f"{days[row]} {rules}"
