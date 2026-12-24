"""전 종목 규칙 계좌 통합 테스트: 고르는 순서, 피할 조건, 월 1회 교체, 거래정지 보유, 모두 취소, 과거 재생 (실제 PostgreSQL 필요)."""

import uuid
from datetime import date, datetime, time, timedelta, timezone
from types import SimpleNamespace

import numpy as np
import pytest
from sqlalchemy import text

from frontier_analytics.collectors.market import published_at
from frontier_analytics.config import get_settings
from frontier_analytics.db import session_factory
from frontier_analytics.instruments.calendar import is_session
from frontier_analytics.jobs import handlers
from frontier_analytics.paper_trading import market_pick
from frontier_analytics.paper_trading.service import PAPER_COSTS
from frontier_analytics.paper_trading.strategy_runner import run_strategy
from frontier_analytics.pattern_research.service import KST
from frontier_analytics.providers.data_go_kr import SOURCE

STOCKS = 40
ACCOUNT = {"name": "전 종목 규칙", "currency": "KRW", "initial_cash": "100000000", "strategy": "market_pick",
           "strategy_params": {"size": 5, "avoid": ["jump_up"]}, "comparison_group": "quant"}


def _id(n):
    """n번째 종목 (번호가 작을수록 거래대금이 크다)."""
    return f"XKRX:{(n + 1) * 10:06}"


def _sessions(first, count):
    days, day = [], first
    while len(days) < count:
        if is_session("XKRX", day):
            days.append(day)
        day += timedelta(days=1)
    return days


def _load(engine, days, close, skip=()):
    """skip: (날짜 위치, 종목 위치) — 거래가 없던 날."""
    with engine.begin() as conn:
        conn.execute(text("INSERT INTO instruments (instrument_id, exchange, symbol, name, currency, asset_type, is_active, external_ids, source) "
                          "VALUES (:i, 'XKRX', :c, :i, 'KRW', 'stock', true, '{}', :s)"),
                     [{"i": _id(n), "c": _id(n)[5:], "s": SOURCE} for n in range(close.shape[1])])
        conn.execute(text("INSERT INTO daily_bars (instrument_id, trade_date, open, high, low, close, volume, currency, adjusted, source, available_at, "
                          "observed_at, revision) VALUES (:i, :d, :c, :h, :l, :c, :v, 'KRW', false, :s, :a, now(), 1)"),
                     [{"i": _id(n), "d": d, "c": round(float(c), 2), "h": round(float(c) * 1.01, 2), "l": round(float(c) * 0.99, 2),
                       "v": 5_000_000 - 100_000 * n, "s": SOURCE, "a": published_at(d)}
                      for t, d in enumerate(days) for n, c in enumerate(close[t]) if (t, n) not in skip])


def _at(day):
    """그날 일봉이 나온 뒤 같은 날 저녁."""
    return datetime.combine(published_at(day).astimezone(KST).date(), time(20), KST).astimezone(timezone.utc)


def _run(account_id, now):
    with session_factory()() as session:
        return run_strategy(session, account_id, PAPER_COSTS, (), now)


def _held(client, account_id):
    return {p["instrument_id"] for p in client.get(f"/api/v1/paper/accounts/{account_id}").json()["positions"]}


@pytest.fixture
def market(migrated_db):
    """마지막 장은 2024-03-06. 3월 첫 장(03-04)에 거래대금 1위 종목이 10% 오른다."""
    days = [d for d in _sessions(date(2023, 1, 2), 330) if d <= date(2024, 3, 6)]
    close = np.full((len(days), STOCKS), 10000.0)
    march = days.index(date(2024, 3, 4))
    close[march:, 0] = 11000
    # 4번 종목은 3월 첫 장부터 거래정지
    _load(migrated_db, days, close, {(t, 3) for t in range(march, len(days))})
    return days, march


def test_picks_by_turnover_and_rebalances_once_a_month(client, market):
    days, march = market
    created = client.post("/api/v1/paper/accounts", json=ACCOUNT)
    assert created.status_code == 201, created.text
    account = created.json()
    assert account["data_source"] == SOURCE and account["strategy_params"]["avoid_days"] == 1

    first = _run(account["id"], _at(days[march - 5]))
    assert first["selection"]["picked"] == [_id(n) for n in range(5)]
    assert {o["status"] for o in first["orders"]} == {"pending"} and len(first["orders"]) == 5
    again = _run(account["id"], _at(days[march - 2]))
    assert again["skipped"] == "already rebalanced this month" and again["orders"] == []
    assert _held(client, account["id"]) == {_id(n) for n in range(5)}

    # 3월: 급등한 1번은 빼고 팔며, 거래정지된 4번은 그대로 두고 나머지 네 자리를 채운다
    second = _run(account["id"], _at(days[march]))
    assert second["selection"]["avoided"] == {"jump_up": 1}
    assert [(o["instrument_id"], o["side"]) for o in second["orders"]][0] == (_id(0), "sell")
    assert {"instrument_id": _id(3), "as_of_trade_date": "2024-03-04", "skipped": "cannot be sold today"} in second["plans"]
    _run(account["id"], _at(days[march + 2]))
    assert _held(client, account["id"]) == {_id(n) for n in (1, 2, 3, 4, 5)}
    after = client.get(f"/api/v1/paper/accounts/{account['id']}").json()
    assert float(after["cash"]) >= 0 and {p["name"] for p in after["positions"]} == {_id(n) for n in (1, 2, 3, 4, 5)}
    # 화면에 보여 줄 선정 기록: 고른 종목, 피한 종목과 이유, 팔지 못해 남긴 종목
    state = after["strategy_state"]
    assert state["trade_date"] == "2024-03-04" and state["labels"] == {"jump_up": "급등"} and state["kept_unsold"] == [_id(3)]
    assert state["excluded"] == [{"instrument_id": _id(0), "name": _id(0), "reasons": ["jump_up"]}]
    assert [p["instrument_id"] for p in state["picked"]] == [_id(n) for n in (1, 2, 4, 5)]
    orders = client.get(f"/api/v1/paper/accounts/{account['id']}/orders").json()
    assert all(o["name"] == o["instrument_id"] for o in orders)


def test_failure_saves_no_order_and_retry_places_all(client, market, monkeypatch):
    days, march = market
    account = client.post("/api/v1/paper/accounts", json=ACCOUNT).json()
    real, calls = market_pick.place_order, []

    def broken(*args, **kwargs):
        calls.append(1)
        if len(calls) == 3:
            raise RuntimeError("stopped")
        return real(*args, **kwargs)

    monkeypatch.setattr(market_pick, "place_order", broken)
    with pytest.raises(RuntimeError):
        _run(account["id"], _at(days[march]))
    assert client.get(f"/api/v1/paper/accounts/{account['id']}/orders").json() == []
    assert len(_run(account["id"], _at(days[march]))["orders"]) == 5


def test_disclosure_known_by_now_is_avoided(client, market, migrated_db):
    days, march = market
    now = _at(days[march - 2])
    with migrated_db.begin() as conn:
        for n, when in ((0, now - timedelta(hours=1)), (1, now + timedelta(hours=1)), (2, now - timedelta(days=30))):
            item = f"00000000-0000-0000-0000-00000000000{n}"
            conn.execute(text("INSERT INTO news_items (id, kind, source, external_id, title, url, publisher, category, case_id, published_at, "
                              "date_only, available_at, observed_at, synthetic) VALUES (:id, 'disclosure', 'opendart', :x, '유상증자결정', 'u', 'p', "
                              "'capital', :id, :a, false, :a, now(), false)"), {"id": item, "x": item, "a": when})
            conn.execute(text("INSERT INTO news_item_instruments VALUES (:id, :i)"), {"id": item, "i": _id(n)})
    account = client.post("/api/v1/paper/accounts", json={
        **ACCOUNT, "strategy_params": {"size": 5, "avoid": ["disclosure:paid_capital_increase"]}}).json()
    # 방금 나온 공시만 피한다. 아직 안 나온 공시와 오래된 공시는 영향이 없다
    assert _run(account["id"], now)["selection"]["picked"] == [_id(n) for n in range(1, 6)]


def test_small_account_skips_shares_it_cannot_afford(client, market, migrated_db):
    days, march = market
    with migrated_db.begin() as conn:
        # 거래대금 1·2위 종목만 비싸다 (거래대금 순위는 그대로)
        conn.execute(text("UPDATE daily_bars SET open = open * 10, high = high * 10, low = low * 10, close = close * 10, volume = volume / 10 "
                          "WHERE instrument_id IN (:a, :b)"), {"a": _id(0), "b": _id(1)})
    account = client.post("/api/v1/paper/accounts", json={**ACCOUNT, "initial_cash": "100000"}).json()
    outcome = _run(account["id"], _at(days[march - 5]))
    assert outcome["selection"]["picked"] == [_id(n) for n in range(2, 7)] and outcome["selection"]["unaffordable"] == 2
    assert {o["quantity"] for o in outcome["orders"]} == {1}


def test_old_prices_place_no_order(client, market):
    days, _ = market
    account = client.post("/api/v1/paper/accounts", json=ACCOUNT).json()
    outcome = _run(account["id"], _at(days[-1]) + timedelta(days=10))
    assert outcome["skipped"] == f"no fresh {SOURCE} prices" and outcome["orders"] == []


def test_runs_after_market_prices_are_up_to_date(client, monkeypatch):
    account = client.post("/api/v1/paper/accounts", json=ACCOUNT).json()
    run = SimpleNamespace(id=uuid.uuid4(), status="succeeded", error=None, params={"caught_up": False})
    monkeypatch.setattr(handlers, "get_provider", lambda *_: SimpleNamespace(info=SimpleNamespace(source=SOURCE)))
    monkeypatch.setattr(handlers, "ingest_market_bars", lambda *_: run)
    kind = handlers.JOB_KINDS["ingest_market_bars"]
    with session_factory()() as session:
        assert "strategies" not in kind.run(session, kind.schema(), get_settings(), uuid.uuid4())
        run.params["caught_up"] = True
        outcome = kind.run(session, kind.schema(), get_settings(), uuid.uuid4())
    assert outcome["strategies"] == [{"account_id": account["id"], "orders": 0, "skipped": f"no fresh {SOURCE} prices"}]
    assert len(client.get(f"/api/v1/paper/accounts/{account['id']}/equity").json()["points"]) == 1


def test_replay_uses_the_same_rules(client, market):
    days, march = market
    account = client.post("/api/v1/paper/accounts", json={**ACCOUNT, "replay_start": _at(days[march - 6]).isoformat()}).json()
    advanced = client.post(f"/api/v1/paper/accounts/{account['id']}/advance", json={"to": _at(days[-1]).isoformat()})
    assert advanced.status_code == 200, advanced.text
    assert {p["instrument_id"] for p in advanced.json()["positions"]} == {_id(n) for n in (1, 2, 3, 4, 5)}


@pytest.mark.parametrize("change", [
    {"currency": "USD"}, {"instrument_ids": ["XKRX:005930"]}, {"strategy_params": {"size": 1}},
    {"strategy_params": {"avoid": ["없는 조건"]}}, {"strategy_params": {"avoid": "jump_up"}}, {"strategy_params": {"avoid": [["x"]]}},
    {"strategy_params": {"unknown": 1}},
])
def test_wrong_settings_are_rejected(client, change):
    assert client.post("/api/v1/paper/accounts", json={**ACCOUNT, **change}).status_code == 400


def test_backtest_does_not_accept_it(client):
    assert client.post("/api/v1/backtests", json={"instrument_id": "XKRX:005930", "strategy": "market_pick"}).status_code == 422
