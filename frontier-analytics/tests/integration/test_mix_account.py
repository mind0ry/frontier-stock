"""한 계좌를 시장 ETF·전 종목 규칙·단타로 나눈 계좌(mix) 통합 테스트: 몫대로 담기, 서로의 종목을 건드리지 않기, 비율 변경,
출금 예정, 몫별 손익, 잘못된 비율 거절 (실제 PostgreSQL 필요)."""

import uuid
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import text

from frontier_analytics.collectors.market import published_at
from frontier_analytics.db import session_factory
from frontier_analytics.instruments.calendar import is_session
from frontier_analytics.paper_trading.allocation import INDEX_ID
from frontier_analytics.paper_trading.reserve import set_reserve
from frontier_analytics.paper_trading.service import PAPER_COSTS
from frontier_analytics.paper_trading.strategy_runner import run_strategy
from frontier_analytics.providers.data_go_kr import SOURCE
from frontier_analytics.storage.minute_bars import MinuteBar, store_minutes

KST = ZoneInfo("Asia/Seoul")
STOCKS = 30
CASH = Decimal(100_000_000)
ACCOUNT = {"name": "내 계좌", "currency": "KRW", "initial_cash": str(CASH), "strategy": "mix",
           "strategy_params": {"weights": {"index": 40, "market_pick": 40, "day_trade": 10}, "market_pick": {"size": 5, "avoid": []}, "day_trade": {"watch": 5}}}


def _id(n):
    return f"XKRX:{(n + 1) * 10:06}"


def _add_day(engine, *days):
    ids = [(_id(n), 10_000, 5_000_000 - 100_000 * n) for n in range(STOCKS)] + [(INDEX_ID, 40_000, 3_000_000)]
    with engine.begin() as conn:
        conn.execute(text("INSERT INTO daily_bars (instrument_id, trade_date, open, high, low, close, volume, currency, adjusted, source, "
                          "available_at, observed_at, revision) VALUES (:i, :d, :p, :p, :p, :p, :v, 'KRW', false, :s, :a, now(), 1)"),
                     [{"i": i, "d": day, "p": p, "v": v, "s": SOURCE, "a": published_at(day)} for day in days for i, p, v in ids])


@pytest.fixture
def days(migrated_db, client):
    """시세가 있는 260거래일(2025-03-07까지)과 그 뒤 거래일 10일. 모두 같은 달 안에서 움직이게 잡았다."""
    found, day = [], date(2025, 3, 7)
    while len(found) < 260:
        if is_session("XKRX", day):
            found.insert(0, day)
        day -= timedelta(days=1)
    day = date(2025, 3, 8)
    while len(found) < 270:
        if is_session("XKRX", day):
            found.append(day)
        day += timedelta(days=1)
    with migrated_db.begin() as conn:
        conn.execute(text("INSERT INTO instruments (instrument_id, exchange, symbol, name, currency, asset_type, is_active, external_ids, source) "
                          "VALUES (:i, 'XKRX', :c, :i, 'KRW', :t, true, '{}', :s)"),
                     [{"i": _id(n), "c": _id(n)[5:], "t": "stock", "s": SOURCE} for n in range(STOCKS)]
                     + [{"i": INDEX_ID, "c": INDEX_ID[5:], "t": "etf", "s": SOURCE}])
    _add_day(migrated_db, *found[:260])
    return found


def _at(day, *clock):
    return datetime.combine(day, time(*clock), KST).astimezone(timezone.utc)


def _run(account_id, now, part=None):
    with session_factory()() as session:
        return run_strategy(session, uuid.UUID(account_id), PAPER_COSTS, (), now, part=part)


def _get(client, account_id):
    return client.get(f"/api/v1/paper/accounts/{account_id}").json()


def _parts(account):
    return {p["key"]: p for p in account["allocation"]}


def _quantities(account):
    return {p["instrument_id"]: p["quantity"] for p in account["positions"]}


def _breakouts(day, ids, until=(15, 20)):
    """첫 30분 고가를 거래량과 함께 뚫고 그 값에 머무는 1분봉."""
    with session_factory()() as session:
        for i in ids:
            rows = []
            for m in range(380):
                at = datetime.combine(day, time(9, 0), KST) + timedelta(minutes=m)
                price, volume = (10_000, 20_000) if m < 30 else (10_100, 100_000)
                if at.time() < time(*until):
                    rows.append(MinuteBar(i, at, Decimal(price), Decimal(price + 10), Decimal(price - 10), Decimal(price), volume, "kis"))
            store_minutes(session, rows, datetime.now(timezone.utc))
        session.commit()


@pytest.fixture
def filled(client, migrated_db, days):
    """첫 선정이 모두 체결된 계좌. 반환: (계좌 id, 그다음 거래일들)."""
    created = client.post("/api/v1/paper/accounts", json=ACCOUNT)
    assert created.status_code == 201, created.text
    account_id = created.json()["id"]
    # days[259]의 시세는 days[260] 13시에 나온다 → days[261] 시가에 체결 → days[262] 13시에 확인
    outcome = _run(account_id, _at(days[260], 14, 0), "market_pick")
    assert len(outcome["orders"]) == 6, outcome
    _add_day(migrated_db, days[260], days[261])
    _run(account_id, _at(days[262], 14, 0), "market_pick")
    return account_id, days[263:]


def test_buys_each_method_in_proportion(client, filled):
    account = _get(client, filled[0])
    assert set(_quantities(account)) == {INDEX_ID, *(_id(n) for n in range(5))}
    parts = _parts(account)
    assert [(k, p["weight"]) for k, p in parts.items()] == [
        ("issue", 0), ("day_trade", 10), ("market_pick", 40), ("index", 40), ("cash", 10)]
    assert abs(Decimal(parts["index"]["actual"]) - 40) < 1 and abs(Decimal(parts["market_pick"]["actual"]) - 40) < 1
    assert Decimal(parts["day_trade"]["value"]) == 0
    # 모두 합치면 계좌 평가액이고, 손익을 합치면 계좌 손익이다
    assert sum(Decimal(p["value"]) for p in parts.values()) == Decimal(account["equity"])
    profit = sum(Decimal(p["profit"]) for p in parts.values() if p["profit"] is not None)
    assert abs(profit - (Decimal(account["equity"]) - CASH)) < Decimal("0.01")


def test_day_trade_uses_its_share_and_never_touches_other_holdings(client, filled):
    account_id, days = filled
    before = _get(client, account_id)
    _breakouts(days[0], [_id(n) for n in range(12)])
    _run(account_id, _at(days[0], 10, 0), "day_trade")
    middle = _get(client, account_id)
    state = middle["strategy_state"]["day_trade"]
    # 들고 있는 5종목을 뺀 다음 5종목을 보고, 몫(10%)의 절반(배우는 초반)만 자본으로 삼는다
    assert state["watch"] == [_id(n) for n in range(5, 10)]
    assert abs(Decimal(state["equity"]) - Decimal(before["equity"]) / 20) < 1
    assert len(state["open"]) == 3 and Decimal(_parts(middle)["day_trade"]["value"]) > 0
    # 전 종목 규칙의 선정 기록은 그대로 남는다
    assert middle["strategy_state"]["trade_date"] == before["strategy_state"]["trade_date"]

    _run(account_id, _at(days[0], 15, 50), "day_trade")
    after = _get(client, account_id)
    assert _quantities(after) == _quantities(before)
    day = _parts(after)["day_trade"]
    assert Decimal(day["value"]) == 0
    assert abs(Decimal(day["profit"]) - Decimal(after["strategy_state"]["day_trade"]["pnl"])) < Decimal("0.01")
    assert abs(Decimal(after["cash"]) - Decimal(before["cash"]) - Decimal(day["profit"])) < Decimal("0.01")


def test_day_that_lost_its_data_only_sells_day_trades(client, filled):
    account_id, days = filled
    before = _quantities(_get(client, account_id))
    _breakouts(days[0], [_id(n) for n in range(5, 10)], until=(9, 50))
    _run(account_id, _at(days[0], 10, 0), "day_trade")
    assert _quantities(_get(client, account_id)) != before
    _run(account_id, _at(days[1], 8, 55), "day_trade")
    assert _quantities(_get(client, account_id)) == before


def test_monthly_selection_ignores_open_day_trades(client, migrated_db, filled):
    """단타로 든 종목이 있을 때 비율을 다시 맞춰도 그 종목을 팔거나 전 종목 규칙의 보유로 세지 않는다."""
    account_id, days = filled
    _add_day(migrated_db, days[0])
    _breakouts(days[1], [_id(n) for n in range(5, 10)])
    _run(account_id, _at(days[1], 10, 0), "day_trade")
    trading = {p["instrument_id"] for p in _get(client, account_id)["strategy_state"]["day_trade"]["open"]}
    client.put(f"/api/v1/paper/accounts/{account_id}/allocation", json={"weights": {"index": 20, "market_pick": 20, "day_trade": 10}})
    outcome = _run(account_id, _at(days[1], 14, 0), "market_pick")
    assert trading and outcome["orders"] and not trading & {o["instrument_id"] for o in outcome["orders"]}
    assert {p["instrument_id"] for p in _get(client, account_id)["strategy_state"]["day_trade"]["open"]} == trading


def test_reserve_while_day_trading_sells_only_the_other_holdings(client, filled):
    account_id, days = filled
    _breakouts(days[0], [_id(n) for n in range(5, 10)])
    _run(account_id, _at(days[0], 10, 0), "day_trade")
    trading = {p["instrument_id"] for p in _get(client, account_id)["strategy_state"]["day_trade"]["open"]}
    with session_factory()() as session:
        _, orders = set_reserve(session, uuid.UUID(account_id), Decimal(50_000_000), None, PAPER_COSTS, (), _at(days[0], 10, 1))
    assert orders and trading and not trading & {o["instrument_id"] for o in orders}


def test_changing_weights_rebalances_once_within_the_same_month(client, migrated_db, filled):
    account_id, days = filled
    changed = client.put(f"/api/v1/paper/accounts/{account_id}/allocation", json={"weights": {"index": 60, "market_pick": 20}})
    assert changed.status_code == 200 and _parts(changed.json())["cash"]["weight"] == 20
    _add_day(migrated_db, days[0])
    now = _at(days[1], 14, 0)
    assert _get(client, account_id)["strategy_state"]["trade_date"][:7] == days[0].isoformat()[:7]
    outcome = _run(account_id, now, "market_pick")
    assert {(o["instrument_id"] == INDEX_ID, o["side"]) for o in outcome["orders"]} == {(True, "buy"), (False, "sell")}
    assert _run(account_id, now, "market_pick")["skipped"] == "already rebalanced this month"
    # 단타 몫이 0이면 단타를 시작하지 않는다
    assert _run(account_id, _at(days[1], 10, 0), "day_trade")["skipped"] == "nothing to trade today"
    # 다음 거래일 시가에 체결되면 새 비율에 가깝다
    _add_day(migrated_db, days[1], days[2])
    _run(account_id, _at(days[3], 14, 0), "market_pick")
    parts = _parts(_get(client, account_id))
    assert abs(Decimal(parts["index"]["actual"]) - 60) < 1 and abs(Decimal(parts["market_pick"]["actual"]) - 20) < 1


def test_default_has_no_etf_and_uses_learned_conditions(client, migrated_db, days):
    import uuid as ids

    from frontier_analytics.pattern_research.issues import IssuePlaybook

    account = client.post("/api/v1/paper/accounts", json={**ACCOUNT, "strategy_params": {"market_pick": {"size": 5}}}).json()
    assert [(p["key"], p["weight"]) for p in account["allocation"]] == [("issue", 50), ("day_trade", 15), ("market_pick", 25), ("cash", 10)]
    conditions = [{"signal": "calm", "role": "avoid"}, {"signal": "jump_up", "role": None}, {"signal": "year_high", "role": "prefer"}]
    with session_factory()() as session:
        session.add(IssuePlaybook(id=ids.uuid4(), data_source=SOURCE, synthetic=False, summary={"conditions": conditions}, entries=[],
                                  created_at=datetime(2024, 1, 1, tzinfo=timezone.utc)))
        session.commit()
    outcome = _run(account["id"], _at(days[260], 14, 0), "market_pick")
    assert INDEX_ID not in {o["instrument_id"] for o in outcome["orders"]}
    state = _get(client, account["id"])["strategy_state"]
    assert state["learned"] is True and set(state["labels"]) == {"calm", "year_high"} and state["index_missing"] is False


def test_same_weights_change_nothing_and_bad_weights_are_refused(client, filled):
    account_id, _ = filled
    url = f"/api/v1/paper/accounts/{account_id}/allocation"
    same = client.put(url, json={"weights": {"index": 40, "market_pick": 40, "day_trade": 10}}).json()
    assert same["strategy_params"]["revision"] == 0
    for bad in ({"day_trade": 31}, {"index": 96}, {"index": 50, "market_pick": 50}, {"index": -1, "market_pick": 50}, {}):
        assert client.put(url, json={"weights": bad}).status_code == 400, bad
    assert client.put(url, json={"weights": {"bitcoin": 10}}).status_code == 422
    single = client.post("/api/v1/paper/accounts", json={"name": "단타만", "currency": "KRW", "initial_cash": "1000000", "strategy": "day_trade"})
    assert single.json()["allocation"] is None
    assert client.put(f"/api/v1/paper/accounts/{single.json()['id']}/allocation", json={"weights": {"index": 10}}).status_code == 400
