"""단타 모의 계좌 통합 테스트: 장중에 여러 번 돌려도 체결이 한 번만 적히는 것, 마감 정리, 뒤늦은 분봉, 한 달 손실 한도,
과거 검증, 1분봉 수집 작업 (실제 PostgreSQL 필요)."""

import uuid
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import text

from frontier_analytics.collectors.market import published_at
from frontier_analytics.config import get_settings
from frontier_analytics.db import session_factory
from frontier_analytics.instruments.calendar import is_session
from frontier_analytics.jobs import handlers
from frontier_analytics.paper_trading import day_lesson
from frontier_analytics.paper_trading import day_runner
from frontier_analytics.paper_trading.day_trade import DayTrade
from frontier_analytics.paper_trading.models import PaperAccount
from frontier_analytics.paper_trading.service import PAPER_COSTS
from frontier_analytics.paper_trading.strategy_runner import run_strategy
from frontier_analytics.providers.data_go_kr import SOURCE
from frontier_analytics.storage.minute_bars import MinuteBar, store_minutes

KST = ZoneInfo("Asia/Seoul")
MINUTES = "kis"
STOCKS = 8
ACCOUNT = {"name": "단타", "currency": "KRW", "initial_cash": "10000000", "strategy": "day_trade", "strategy_params": {"watch": 5}}


def _id(n):
    return f"XKRX:{(n + 1) * 10:06}"


def _sessions(first, count):
    days, day = [], first
    while len(days) < count:
        if is_session("XKRX", day):
            days.append(day)
        day += timedelta(days=1)
    return days


def _at(day, clock):
    return datetime.combine(day, time(*clock), KST).astimezone(timezone.utc)


def _bars(day, n, shape, until=(15, 20)):
    """n번째 종목의 하루 분봉. shape: up(뚫고 목표가까지), down(뚫었다가 손절), quiet(조용함)."""
    start = datetime.combine(day, time(9, 0), KST)
    rows = []
    for m in range(380):
        o = h = lo = c = 10_050
        volume = 500
        if m < 30:
            h, lo, volume = 10_100, 10_000, 1000
        elif shape != "quiet" and m == 31:
            c = h = 10_200
            volume = 5000
        elif shape != "quiet" and 32 <= m < 40:
            o = h = lo = c = 10_200
        elif shape == "up" and m == 40:
            o, c, h, lo = 10_200, 10_650, 10_700, 10_200
        elif shape == "down" and m == 40:
            o, c, h, lo = 10_200, 9_950, 10_200, 9_900
        at = start + timedelta(minutes=m)
        if at.time() < time(*until):
            rows.append(MinuteBar(_id(n), at, Decimal(o), Decimal(h), Decimal(lo), Decimal(c), volume, MINUTES))
    return rows


@pytest.fixture
def market(migrated_db, client):
    """일봉 15거래일(번호가 작을수록 거래대금이 크다)과 그 뒤 거래일 이틀."""
    days = _sessions(date(2025, 3, 3), 17)
    with migrated_db.begin() as conn:
        conn.execute(text("INSERT INTO instruments (instrument_id, exchange, symbol, name, currency, asset_type, is_active, external_ids, source) "
                          "VALUES (:i, 'XKRX', :c, :i, 'KRW', 'stock', true, '{}', :s)"),
                     [{"i": _id(n), "c": _id(n)[5:], "s": SOURCE} for n in range(STOCKS)])
        conn.execute(text("INSERT INTO daily_bars (instrument_id, trade_date, open, high, low, close, volume, currency, adjusted, source, available_at, "
                          "observed_at, revision) VALUES (:i, :d, 10000, 10100, 9900, 10000, :v, 'KRW', false, :s, :a, now(), 1)"),
                     [{"i": _id(n), "d": d, "v": 5_000_000 - 100_000 * n, "s": SOURCE, "a": published_at(d)}
                      for d in days[:15] for n in range(STOCKS)])
    return days[15], days[16]


def _store(day, shapes, until=(15, 20)):
    with session_factory()() as session:
        for n, shape in enumerate(shapes):
            store_minutes(session, _bars(day, n, shape, until), datetime.now(timezone.utc))
        session.commit()


def _run(account_id, now):
    with session_factory()() as session:
        return run_strategy(session, uuid.UUID(account_id), PAPER_COSTS, (), now)


def _orders(client, account_id):
    return sorted(client.get(f"/api/v1/paper/accounts/{account_id}/orders").json(), key=lambda o: (o["created_at"], o["side"]))


def test_account_takes_safe_rules_only(client, market):
    created = client.post("/api/v1/paper/accounts", json=ACCOUNT)
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["data_source"] == SOURCE and body["strategy_params"]["risk_per_trade"] == "0.3"
    assert body["strategy_params"]["minute_source"] == MINUTES
    for bad in ({"risk_per_trade": 5}, {"daily_loss": 10}, {"exit_at": "15:29"}):
        refused = client.post("/api/v1/paper/accounts", json={**ACCOUNT, "name": "위험", "strategy_params": bad})
        assert refused.status_code == 400, refused.text
    assert client.post("/api/v1/paper/accounts", json={**ACCOUNT, "name": "종목 지정", "instrument_ids": [_id(0)]}).status_code == 400


def test_runs_through_the_day_without_writing_a_fill_twice(client, market):
    day, _ = market
    account = client.post("/api/v1/paper/accounts", json=ACCOUNT).json()
    _store(day, ["up", "down", "quiet", "quiet", "quiet", "up"])

    # 장 시작 전: 볼 종목만 정한다 (거래대금 상위 5종목, 6번째는 보지 않는다)
    assert _run(account["id"], _at(day, (8, 55)))["days"][0]["recorded"] == 0
    state = client.get(f"/api/v1/paper/accounts/{account['id']}").json()["strategy_state"]
    assert state["watch"] == [_id(n) for n in range(5)] and state["trades"] == []

    # 09:35: 두 종목을 샀다
    assert _run(account["id"], _at(day, (9, 35)))["days"][0]["recorded"] == 2
    state = client.get(f"/api/v1/paper/accounts/{account['id']}").json()["strategy_state"]
    assert [p["instrument_id"] for p in state["open"]] == [_id(0), _id(1)]
    assert state["open"][0]["stop"] and state["limits"]["per_trade"].startswith("15000")
    # 같은 때에 다시 돌려도 더 적지 않는다
    assert _run(account["id"], _at(day, (9, 35)))["days"][0]["recorded"] == 0

    # 09:45: 하나는 목표가, 하나는 손절
    assert _run(account["id"], _at(day, (9, 45)))["days"][0]["recorded"] == 2
    closing = _run(account["id"], _at(day, (15, 45)))["days"][0]
    assert closing == {"day": day.isoformat(), "recorded": 0, "halted": None, "final": True}

    orders = _orders(client, account["id"])
    assert [(o["instrument_id"], o["side"], o["status"], o["fill_timing"]) for o in orders] == [
        (_id(0), "buy", "filled", "intraday"), (_id(1), "buy", "filled", "intraday"),
        (_id(0), "sell", "filled", "intraday"), (_id(1), "sell", "filled", "intraday")]
    state = client.get(f"/api/v1/paper/accounts/{account['id']}").json()
    trades = {t["instrument_id"]: t for t in state["strategy_state"]["trades"]}
    assert trades[_id(0)]["reason_label"] == "목표가" and trades[_id(1)]["reason_label"] == "손절"
    assert Decimal(trades[_id(0)]["pnl"]) > 0 > Decimal(trades[_id(1)]["pnl"])
    # 배우는 초반이라 절반만 쓴다. 손절은 쓴 자본의 0.3% 안팎, 하루를 넘겨 든 종목이 없고 현금은 손익만큼만 달라졌다
    assert Decimal(-34_000) < Decimal(trades[_id(1)]["pnl"])
    assert state["positions"] == []
    assert Decimal(state["cash"]) == Decimal(10_000_000) + Decimal(state["strategy_state"]["pnl"])
    assert state["strategy_state"]["wins"] == 1 and state["strategy_state"]["final"] is True


def test_one_run_after_the_close_matches_running_all_day(client, market):
    day, _ = market
    _store(day, ["up", "down", "up", "quiet", "quiet"])
    live = client.post("/api/v1/paper/accounts", json=ACCOUNT).json()
    for clock in ((9, 20), (9, 33), (9, 41), (10, 30), (13, 0), (15, 16), (15, 50)):
        _run(live["id"], _at(day, clock))
    once = client.post("/api/v1/paper/accounts", json={**ACCOUNT, "name": "한 번에"}).json()
    _run(once["id"], _at(day, (15, 50)))

    def fills(account_id):
        return [(o["instrument_id"], o["side"], o["quantity"], o["fill_price"], o["created_at"]) for o in _orders(client, account_id)]

    assert fills(live["id"]) == fills(once["id"]) and len(fills(live["id"])) == 6
    cash = [client.get(f"/api/v1/paper/accounts/{a['id']}").json()["cash"] for a in (live, once)]
    assert cash[0] == cash[1]


def test_data_that_stops_is_closed_out_the_next_day(client, market):
    day, following = market
    account = client.post("/api/v1/paper/accounts", json=ACCOUNT).json()
    # 10시까지만 분봉이 들어오고 끊겼다: 산 종목이 그대로 남는다
    _store(day, ["quiet", "quiet", "quiet", "quiet", "quiet"])
    _store(day, ["quiet"], until=(9, 0))
    with session_factory()() as session:
        store_minutes(session, [b for b in _bars(day, 0, "up") if b.bar_time.astimezone(KST).time() < time(9, 38)], datetime.now(timezone.utc))
        session.commit()
    _run(account["id"], _at(day, (10, 0)))
    # 다음 날 아침에 돌리면 어제 것을 마지막 값에 정리한다
    result = _run(account["id"], _at(following, (8, 55)))
    assert [d["final"] for d in result["days"]] == [True, False]
    assert client.get(f"/api/v1/paper/accounts/{account['id']}").json()["positions"] == []


def test_bars_that_arrive_late_do_not_create_past_buys(client, market):
    day, _ = market
    account = client.post("/api/v1/paper/accounts", json=ACCOUNT).json()
    _store(day, ["quiet", "quiet", "quiet", "quiet", "quiet"])
    _run(account["id"], _at(day, (10, 30)))
    # 09:31의 돌파 분봉이 10:30 뒤에야 들어왔다 (같은 키는 덮어쓰지 않으므로 지우고 넣는다)
    with session_factory()() as session:
        session.execute(text("DELETE FROM minute_bars WHERE instrument_id = :i"), {"i": _id(0)})
        store_minutes(session, _bars(day, 0, "up"), datetime.now(timezone.utc))
        session.commit()
    _run(account["id"], _at(day, (15, 50)))
    state = client.get(f"/api/v1/paper/accounts/{account['id']}").json()
    assert _orders(client, account["id"]) == [] and state["strategy_state"]["late_signals"] >= 1
    assert Decimal(state["cash"]) == Decimal(10_000_000)


def test_monthly_loss_limit_blocks_the_rest_of_the_month(client, market):
    day, following = market
    account = client.post("/api/v1/paper/accounts", json=ACCOUNT).json()
    _store(day, ["quiet"] * 5)
    _run(account["id"], _at(day, (15, 50)))
    # 그 달에 6%를 잃은 것으로 만든다
    with session_factory()() as session:
        row = session.get(PaperAccount, uuid.UUID(account["id"]))
        row.strategy_state = {**row.strategy_state, "pnl": "-600000"}
        session.commit()
    _store(following, ["up", "up", "quiet", "quiet", "quiet"])
    _run(account["id"], _at(following, (15, 50)))
    state = client.get(f"/api/v1/paper/accounts/{account['id']}").json()["strategy_state"]
    assert state["halted"] == "monthly_loss" and "이번 달" in state["halted_label"]
    assert _orders(client, account["id"]) == []


def test_reserved_cash_is_not_used(client, market):
    day, _ = market
    account = client.post("/api/v1/paper/accounts", json=ACCOUNT).json()
    assert client.put(f"/api/v1/paper/accounts/{account['id']}/reserve", json={"amount": "9500000"}).status_code == 200
    _store(day, ["up", "quiet", "quiet", "quiet", "quiet"])
    _run(account["id"], _at(day, (15, 50)))
    buy = next(o for o in _orders(client, account["id"]) if o["side"] == "buy")
    # 쓸 수 있는 50만 원의 20%까지만 산다
    assert Decimal(buy["fill_price"]) * buy["quantity"] <= Decimal(100_000)


def test_backtest_uses_the_same_rules(client, market):
    day, following = market
    _store(day, ["up", "down", "quiet", "quiet", "quiet"])
    _store(following, ["quiet", "quiet", "up", "quiet", "quiet"])
    account = client.post("/api/v1/paper/accounts", json=ACCOUNT).json()
    _run(account["id"], _at(day, (15, 50)))
    _run(account["id"], _at(following, (15, 50)))
    with session_factory()() as session:
        result = day_runner.run_backtest(session, MINUTES, SOURCE, DayTrade(watch=5), Decimal(10_000_000), PAPER_COSTS)
    assert (result["days"], result["trades"], result["enough"]) == (2, 3, False)
    assert result["exits"]["target"]["count"] == 2 and result["exits"]["stop"]["label"] == "손절"
    cash = Decimal(client.get(f"/api/v1/paper/accounts/{account['id']}").json()["cash"])
    assert abs(Decimal(result["return"]) - (cash / Decimal(10_000_000) - 1)) < Decimal("0.00001")

    job = client.post("/api/v1/jobs", json={"kind": "day_trade_backtest", "params": {"rules": {"watch": 5, "risk_per_trade": 9}}})
    assert job.status_code in (400, 422) or job.json()["status"] in ("queued", "failed"), job.text
    covered = client.get("/api/v1/minute-bars").json()
    assert [(c["source"], c["days"], c["instruments"]) for c in covered] == [(MINUTES, 2, 5)]


def test_every_rule_is_practiced_and_the_learned_one_is_used(client, market):
    day, following = market
    account = client.post("/api/v1/paper/accounts", json=ACCOUNT).json()
    _store(day, ["up", "down", "quiet", "quiet", "quiet"])
    _run(account["id"], _at(day, (15, 50)))
    state = client.get(f"/api/v1/paper/accounts/{account['id']}").json()["strategy_state"]
    assert set(state["lesson"][day.isoformat()]) == set(day_lesson.VARIANTS) and len(state["ranking"]) == len(day_lesson.VARIANTS)
    assert state["plan"]["reason"] == "learning" and state["plan"]["size"] == 0.5
    # 그동안 '거래량 3배'가 뚜렷이 나았던 것으로 만든다 → 다음 날은 그 규칙으로, 금액을 다 쓴다
    good = {f"2025-01-{n:02}": {v: 0.004 + n % 3 * 0.0001 if v == "more_volume" else -0.001 for v in day_lesson.VARIANTS} for n in range(1, 26)}
    with session_factory()() as session:
        row = session.get(PaperAccount, uuid.UUID(account["id"]))
        row.strategy_state = {**row.strategy_state, "lesson": good}
        session.commit()
    _store(following, ["up", "quiet", "quiet", "quiet", "quiet"])
    _run(account["id"], _at(following, (15, 50)))
    state = client.get(f"/api/v1/paper/accounts/{account['id']}").json()["strategy_state"]
    assert (state["variant"], state["plan"]["size"]) == ("more_volume", 1.0) and state["rules"]["volume_ratio"] == "3"
    # 배워도 위험 한도는 그대로다
    assert (state["rules"]["risk_per_trade"], state["rules"]["max_position"], state["rules"]["daily_loss"]) == ("0.3", "10", "1")
    assert following.isoformat() in state["lesson"] and len(state["lesson"]) >= 26


def test_minute_job_collects_and_runs_accounts(client, monkeypatch):
    """가짜 공급자로 오늘 분봉을 받고 단타 계좌를 돌린다. 휴장일에는 받지 않고 넘어간다."""
    assert client.post("/api/v1/ingestion/instruments", json={"provider": "fixture"}).status_code == 200
    today = datetime.now(KST).date()
    ids = [i["instrument_id"] for i in client.get("/api/v1/instruments", params={"limit": 200}).json() if i["currency"] == "KRW"]
    for instrument_id in ids:
        client.post("/api/v1/ingestion/daily-bars", json={
            "provider": "fixture", "instrument_ids": [instrument_id], "start": str(today - timedelta(days=20)), "end": str(today)})
    account = client.post("/api/v1/paper/accounts", json={
        **ACCOUNT, "allow_synthetic": True, "data_source": "fixture-synthetic",
        "strategy_params": {"watch": 5, "minute_source": "fixture-synthetic"}}).json()
    with session_factory()() as session:
        body = handlers.JOB_KINDS["ingest_minute_bars"].schema(provider="fixture")
        result = handlers.JOB_KINDS["ingest_minute_bars"].run(session, body, get_settings(), uuid.uuid4())
    assert result["strategies"][0]["account_id"] == account["id"]
    if is_session("XKRX", today):
        assert result["status"] in ("succeeded", "partial") and result["instruments"] >= 1
        state = client.get(f"/api/v1/paper/accounts/{account['id']}").json()["strategy_state"]
        assert state["day"] == today.isoformat()
    else:
        assert result["skipped"] == "market is closed today"


def test_one_stock_never_exceeds_three_percent_of_the_account(client, market):
    day, _ = market
    # 규칙으로 허용되는 가장 큰 값을 넣어도 계좌의 3%를 넘지 못한다
    account = client.post("/api/v1/paper/accounts", json={**ACCOUNT, "strategy_params": {"watch": 5, "max_position": 20, "risk_per_trade": 1}}).json()
    _store(day, ["up", "down", "up", "quiet", "quiet"])
    _run(account["id"], _at(day, (15, 50)))
    buys = [o for o in _orders(client, account["id"]) if o["side"] == "buy"]
    assert len(buys) == 3 and all(Decimal(o["fill_price"]) * o["quantity"] <= Decimal(300_000) for o in buys)
    state = client.get(f"/api/v1/paper/accounts/{account['id']}").json()["strategy_state"]
    assert Decimal(state["limits"]["per_position"]) == 300_000
    refused = client.post("/api/v1/paper/accounts", json={**ACCOUNT, "name": "큰돈", "strategy_params": {"max_position": 21}})
    assert refused.status_code == 400
