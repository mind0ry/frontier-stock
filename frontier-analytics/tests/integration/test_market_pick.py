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
from decimal import Decimal

from frontier_analytics.paper_trading import market_pick, reserve
from frontier_analytics.paper_trading.service import OrderRequest, place_order, settle_pending
from frontier_analytics.paper_trading.snapshots import take_snapshots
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
    # 공시 이벤트를 만들 관심 종목에 보유(주문 체결 뒤) 종목이 들어간다
    _run(account["id"], _at(days[march - 3]))
    with session_factory()() as session:
        assert handlers._watch(session, []) == [_id(n) for n in range(5)]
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


def test_selection_history_compares_picked_and_avoided_stocks(client, market, migrated_db):
    days, march = market
    account = client.post("/api/v1/paper/accounts", json=ACCOUNT).json()
    url = f"/api/v1/paper/accounts/{account['id']}/selections"
    assert client.get(url).json() == []
    _run(account["id"], _at(days[march - 8]))
    _run(account["id"], _at(days[march]))
    with migrated_db.begin() as conn:
        # 피한 1번 종목은 다음 달에 10% 내리고, 고른 2번 종목은 3월 첫 장에 2:1로 분할된다
        conn.execute(text("UPDATE daily_bars SET close = 9900 WHERE instrument_id = :i AND trade_date = :d"), {"i": _id(0), "d": days[-1]})
        conn.execute(text("UPDATE daily_bars SET open = 5000, close = 5000 WHERE instrument_id = :i AND trade_date >= :d"),
                     {"i": _id(1), "d": days[march]})
        conn.execute(text("INSERT INTO price_adjustments (instrument_id, source, ex_date, ratio, uncertainty) VALUES (:i, :s, :d, 0.5, 0)"),
                     {"i": _id(1), "s": SOURCE, "d": days[march]})
    latest, first = client.get(url).json()
    # 2월: 1번 +10%, 분할된 2번 0%, 거래정지된 4번은 뺀 네 종목의 평균
    assert (first["start"], first["end"], first["ongoing"]) == (days[march - 6].isoformat(), days[march].isoformat(), False)
    assert (first["picked"], first["picked_priced"], first["picked_return"], first["excluded"], first["difference"]) == (5, 4, 0.025, 0, None)
    # 3월: 고른 종목은 그대로, 피한 1번은 -10%
    assert latest["ongoing"] and (latest["picked_return"], latest["excluded_return"], latest["difference"]) == (0.0, -0.1, 0.1)
    assert latest["by_reason"] == {"jump_up": {"label": "급등", "count": 1, "return": -0.1}}
    assert client.get("/api/v1/paper/accounts/00000000-0000-0000-0000-000000000001/selections").status_code == 404


def test_preferred_condition_comes_first_then_turnover(client, market):
    days, march = market
    # 급등한 1번만 '먼저 담을 조건'에 걸린다. 비어 있으면 거래대금 순이라 1번이 어차피 첫 번째이므로 순위를 뒤집어 확인한다
    account = client.post("/api/v1/paper/accounts", json={**ACCOUNT, "strategy_params": {"size": 5, "avoid": [], "prefer": ["calm"]}}).json()
    assert account["strategy_params"]["prefer"] == ["calm"]
    outcome = _run(account["id"], _at(days[march]))
    state = client.get(f"/api/v1/paper/accounts/{account['id']}").json()["strategy_state"]
    liked = [p["instrument_id"] for p in state["picked"] if p.get("reasons") == ["calm"]]
    # 값이 움직이지 않은 종목은 모두 calm이라 먼저 오고, 급등해 calm이 아닌 1번은 거래대금 1위여도 밀린다
    assert outcome["selection"]["picked"] == liked and _id(0) not in liked and state["labels"]["calm"] == "변동성 하위"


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


def test_cash_in_downtrend_rests_when_market_etf_is_falling(client, market, migrated_db):
    days, march = market
    with migrated_db.begin() as conn:
        conn.execute(text("INSERT INTO instruments (instrument_id, exchange, symbol, name, currency, asset_type, is_active, external_ids, source) "
                          "VALUES ('XKRX:069500', 'XKRX', '069500', 'KODEX 200', 'KRW', 'etf', true, '{}', :s)"), {"s": SOURCE})
        # 마지막 40거래일 동안 꾸준히 내린다
        conn.execute(text("INSERT INTO daily_bars (instrument_id, trade_date, open, high, low, close, volume, currency, adjusted, source, available_at, "
                          "observed_at, revision) VALUES ('XKRX:069500', :d, :c, :c, :c, :c, 1000000, 'KRW', false, :s, :a, now(), 1)"),
                     [{"d": d, "c": 30000 - 100 * max(0, t - (len(days) - 40)), "s": SOURCE, "a": published_at(d)} for t, d in enumerate(days)])
    resting = client.post("/api/v1/paper/accounts", json={
        **ACCOUNT, "name": "쉬는 계좌", "strategy_params": {"size": 5, "avoid": [], "cash_in_downtrend": True}}).json()
    always = client.post("/api/v1/paper/accounts", json={**ACCOUNT, "strategy_params": {"size": 5, "avoid": []}}).json()
    assert _run(resting["id"], _at(days[-1]))["orders"] == [] and len(_run(always["id"], _at(days[-1]))["orders"]) == 5
    state = client.get(f"/api/v1/paper/accounts/{resting['id']}").json()["strategy_state"]
    assert (state["market_trend"], state["resting"], state["picked"]) == ("bear", True, [])
    assert "resting" not in client.get(f"/api/v1/paper/accounts/{always['id']}").json()["strategy_state"]
    # 쉬는 달에도 그 달에는 다시 고르지 않는다 (주문이 없어도 선정 날짜로 판단)
    assert _run(resting["id"], _at(days[-1]))["skipped"] == "already rebalanced this month"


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
    {"strategy_params": {"unknown": 1}}, {"strategy_params": {"prefer": ["없는 조건"]}},
    {"strategy_params": {"avoid": ["calm"], "prefer": ["calm"]}}, {"strategy_params": {"cash_in_downtrend": "yes"}},
])
def test_wrong_settings_are_rejected(client, change):
    assert client.post("/api/v1/paper/accounts", json={**ACCOUNT, **change}).status_code == 400


def test_backtest_does_not_accept_it(client):
    assert client.post("/api/v1/backtests", json={"instrument_id": "XKRX:005930", "strategy": "market_pick"}).status_code == 422


def test_reserved_cash_is_not_spent_and_shortfall_is_sold_pro_rata(client, market):
    days, march = market
    account = client.post("/api/v1/paper/accounts", json=ACCOUNT).json()
    url = f"/api/v1/paper/accounts/{account['id']}"
    # 처음부터 2천만 원을 잡아 두면 나머지 8천만 원만 나눠 산다
    kept = client.put(f"{url}/reserve", json={"amount": "20000000", "note": "1월 출금"}).json()
    assert kept["orders"] == [] and kept["account"]["available_cash"] == "80000000" and kept["account"]["reserve_shortfall"] == "0"
    first = _run(account["id"], _at(days[march - 8]))
    assert {o["quantity"] for o in first["orders"]} == {1598}  # 8천만 원 / 5종목 / (1만 원 + 비용)
    _run(account["id"], _at(days[march - 6]))
    invested = client.get(url).json()
    assert float(invested["cash"]) >= 20_000_000 and len(invested["positions"]) == 5

    # 3천5백만 원으로 늘리면 모자란 만큼 다섯 종목을 같은 비율로 판다 (가상 주문, 다음 장 시가)
    with session_factory()() as session:
        raised = reserve.set_reserve(session, uuid.UUID(account["id"]), Decimal("35000000"), None, PAPER_COSTS, ())
    # 실제 시각으로는 시세가 오래돼 팔 수 없다: 그때 시각으로 다시 확인한다
    assert raised[1] == []
    with session_factory()() as session:
        locked = session.get(reserve.PaperAccount, uuid.UUID(account["id"]))
        orders = reserve.raise_cash(session, locked, PAPER_COSTS, (), _at(days[march - 6]))
        session.commit()
    assert len(orders) == 5 and len({o["quantity"] for o in orders}) == 1 and all(o["status"] == "pending" for o in orders)
    with session_factory()() as session:
        # 대기 중인 매도가 있으면 다시 팔지 않는다
        assert reserve.raise_cash(session, session.get(reserve.PaperAccount, uuid.UUID(account["id"])), PAPER_COSTS, (), _at(days[march - 6])) == []
    _run(account["id"], _at(days[march - 4]))
    after = client.get(url).json()
    assert float(after["cash"]) >= 35_000_000 and after["reserve_shortfall"] == "0" and len(after["positions"]) == 5
    assert float(after["cash"]) < 36_500_000  # 필요한 만큼만 판다

    # 넘치게 잡을 수 없고, 0으로 풀 수 있다
    assert client.put(f"{url}/reserve", json={"amount": "999999999999"}).status_code == 400
    cleared = client.put(f"{url}/reserve", json={"amount": "0"}).json()["account"]
    assert (cleared["reserved_cash"], cleared["reserve_note"], cleared["available_cash"]) == ("0", None, cleared["cash"])


def test_changing_reserve_cancels_waiting_sales_and_daily_record_retries(client, market):
    days, march = market
    account = client.post("/api/v1/paper/accounts", json={"name": "수동", "currency": "KRW", "initial_cash": "10000000"}).json()
    key, evening = uuid.UUID(account["id"]), _at(days[march - 8])
    with session_factory()() as session:
        place_order(session, OrderRequest(key, _id(1), "buy", 900), PAPER_COSTS, (), now=evening)

    def change(amount, when=evening):
        with session_factory()() as session:
            return reserve.set_reserve(session, key, Decimal(amount), None, PAPER_COSTS, (), when)[1]

    def waiting():
        orders = client.get(f"/api/v1/paper/accounts/{account['id']}/orders").json()
        return [o["quantity"] for o in orders if o["status"] == "pending"]

    small, large = change("2000000")[0]["quantity"], change("4000000")[0]["quantity"]
    # 같은 날 금액을 늘리면 앞 주문을 취소하고 새로 계산한다. 풀면 아무것도 팔지 않는다
    assert small < large and waiting() == [large]
    assert change("0") == [] and waiting() == []
    assert change("4000000")[0]["quantity"] == large

    # 체결될 장이 이미 열렸으면 풀어도 취소하지 않는다
    after_open = _at(days[march - 7]) + timedelta(hours=14)
    change("0", after_open)
    assert waiting() == [large]

    # 전략이 없는 계좌도 매일 평가액을 기록할 때 모자란 현금을 마련한다
    with session_factory()() as session:
        session.get(reserve.PaperAccount, key).reserved_cash = Decimal("6000000")
        session.commit()
        take_snapshots(session, (), _at(days[march - 5]))
    assert len(waiting()) == 1
    with session_factory()() as session:
        take_snapshots(session, (), _at(days[march - 3]))
    assert waiting() == [] and float(client.get(f"/api/v1/paper/accounts/{account['id']}").json()["cash"]) >= 6_000_000


def test_buy_order_cannot_use_reserved_cash(client, market):
    days, _ = market
    account = client.post("/api/v1/paper/accounts", json={"name": "수동", "currency": "KRW", "initial_cash": "1000000"}).json()
    client.put(f"/api/v1/paper/accounts/{account['id']}/reserve", json={"amount": "950000"})
    with session_factory()() as session:
        order, _ = place_order(session, OrderRequest(uuid.UUID(account["id"]), _id(0), "buy", 10, fill_timing="next_open"), PAPER_COSTS, (),
                               now=_at(days[-3]))
        settle_pending(session, session.get(reserve.PaperAccount, uuid.UUID(account["id"])), _at(days[-1]))
        session.commit()
        session.refresh(order)
        # 쓸 수 있는 5만 원으로 살 수 있는 만큼만 산다
        assert (order.status, order.filled_quantity) == ("partially_filled", 4)


def test_monthly_change_waits_for_withdrawal_sales_already_at_the_open(client, market):
    days, march = market
    account = client.post("/api/v1/paper/accounts", json=ACCOUNT).json()
    key = uuid.UUID(account["id"])
    _run(account["id"], _at(days[march - 8]))
    _run(account["id"], _at(days[march - 6]))
    with session_factory()() as session:
        assert len(reserve.set_reserve(session, key, Decimal("30000000"), None, PAPER_COSTS, (), _at(days[march - 1]))[1]) == 5
    # 매도가 체결될 장은 열렸지만 일봉이 아직 없다: 이번에는 미루고 다음 날 바꾼다
    assert _run(account["id"], _at(days[march]))["skipped"] == "waiting for withdrawal sales to settle"
    assert _run(account["id"], _at(days[march + 1]))["selection"]["picked"]


def test_monthly_change_still_happens_when_cash_is_short_for_withdrawal(client, market):
    days, march = market
    account = client.post("/api/v1/paper/accounts", json=ACCOUNT).json()
    key = uuid.UUID(account["id"])
    _run(account["id"], _at(days[march - 8]))
    _run(account["id"], _at(days[march - 6]))
    with session_factory()() as session:
        session.get(reserve.PaperAccount, key).reserved_cash = Decimal("30000000")
        session.commit()
    # 종목을 바꾸는 날: 급등한 1번을 팔고 새 종목을 담되, 투자 금액은 출금 예정 금액을 뺀 만큼으로 줄인다
    outcome = _run(account["id"], _at(days[march]))
    assert outcome["selection"]["picked"] == [_id(n) for n in (1, 2, 4, 5)]
    assert {o["instrument_id"] for o in outcome["orders"] if o["side"] == "sell"} == {_id(n) for n in (0, 1, 2, 4)}
    _run(account["id"], _at(days[march + 2]))
    after = client.get(f"/api/v1/paper/accounts/{account['id']}").json()
    assert float(after["cash"]) >= 29_900_000 and _held(client, account["id"]) == {_id(n) for n in (1, 2, 3, 4, 5)}
