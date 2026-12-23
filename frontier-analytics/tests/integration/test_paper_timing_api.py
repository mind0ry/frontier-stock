"""다음 장 시가 체결과 비교 그룹 평가 통합 테스트 (PostgreSQL 필요): 판단 이전 가격으로 체결하지 않는지, 같은 구간으로 비교하는지."""

from datetime import date, datetime, timezone
from decimal import Decimal as D

import pytest

from frontier_analytics.db import _session_factory
from frontier_analytics.instruments.models import Instrument
from frontier_analytics.normalization.bars import normalize_daily_bar
from frontier_analytics.paper_trading import service as paper
from frontier_analytics.paper_trading.snapshots import take_snapshots
from frontier_analytics.paper_trading.strategy_runner import run_strategy
from frontier_analytics.storage.adjustments import Adjustment, store
from frontier_analytics.storage.market_data import upsert_bars

STOCK, ETF, SOURCE = "XKRX:000001", "XKRX:069500", "test-market"


def _at(day, hour=10):
    """2026년 12월 day일 (UTC). 10시는 한국 장 마감 뒤 19시다."""
    return datetime(2026, 12, day, hour, tzinfo=timezone.utc)


def _bar(day, open_, close, instrument_id=STOCK, volume=10_000):
    return normalize_daily_bar(
        instrument_id=instrument_id, trade_date=date(2026, 12, day), open=open_, high=max(open_, close), low=min(open_, close),
        close=close, volume=volume, currency="KRW", adjusted=False, source=SOURCE, available_at=_at(day, 9), observed_at=_at(day, 9))


@pytest.fixture
def s(client):
    with _session_factory()() as session:
        for instrument_id, kind in ((STOCK, "stock"), (ETF, "etf")):
            session.add(Instrument(instrument_id=instrument_id, exchange="XKRX", symbol=instrument_id[5:], name=instrument_id,
                                   currency="KRW", asset_type=kind, source=SOURCE))
        session.flush()
        upsert_bars(session, [_bar(14, 1000, 1000), _bar(15, 1100, 1200), _bar(16, 1300, 1300)])
        session.commit()
        yield session


def _order(s, account, side, quantity, now, key=None):
    request = paper.OrderRequest(account.id, STOCK, side, quantity, None, "next_open")
    return paper.place_order(s, request, paper.PAPER_COSTS, (), key, now)[0]


def test_fills_at_first_open_after_the_order(s):
    account = paper.create_account(s, "ai", "KRW", D(1_000_000), False, None)
    order = _order(s, account, "buy", 100, _at(14), "k")
    assert (order.status, order.reference_price, order.reference_date) == ("pending", D(1000), date(2026, 12, 14))
    assert account.cash == D(1_000_000) and order.price_date is None
    # 다음 일봉이 나오기 전에는 같은 키로 다시 물어도 대기 중이다
    assert _order(s, account, "buy", 100, _at(15, 8), "k").status == "pending"
    done = _order(s, account, "buy", 100, _at(15), "k")
    assert (done.id, done.status, done.price_date) == (order.id, "filled", date(2026, 12, 15))
    assert done.fill_price == D(1100) * D("1.0005")  # 종가 1200이 아니라 시가
    # 장중에 낸 주문은 그날 시가로 되돌아가지 않는다
    late = _order(s, account, "sell", 100, _at(15, 1), "late")
    paper.apply_corporate_actions(s, account, (), _at(15))
    assert late.status == "pending"
    paper.apply_corporate_actions(s, account, (), _at(16))
    assert late.status == "filled" and late.price_date == date(2026, 12, 16)
    assert paper.performance(s, account.id)["closed_trades"] == 1


def test_gap_up_buys_affordable_quantity_and_sells_go_first(s):
    account = paper.create_account(s, "gap", "KRW", D(100_000), False, None)
    assert _order(s, account, "buy", 99, _at(14)).status == "pending"
    take_snapshots(s, (), _at(15))
    buy = paper.list_orders(s, account.id)[0]
    assert buy.status == "partially_filled" and buy.filled_quantity == 90 and account.cash >= 0
    # 매수가 먼저 접수됐어도 매도 대금으로 산다
    again, sell = _order(s, account, "buy", 50, _at(15)), _order(s, account, "sell", 90, _at(15, 11))
    take_snapshots(s, (), _at(16))
    assert (sell.status, again.status) == ("filled", "filled")


def test_pending_order_is_rejected_after_split_or_without_price(s):
    account = paper.create_account(s, "edge", "KRW", D(1_000_000), False, None)
    split = _order(s, account, "buy", 10, _at(14))
    store(s, STOCK, SOURCE, [Adjustment(date(2026, 12, 15), D("0.5"))])
    paper.apply_corporate_actions(s, account, (), _at(15))
    assert split.status == "rejected" and "corporate action" in split.reject_reason
    halted = _order(s, account, "buy", 10, _at(16))
    paper.apply_corporate_actions(s, account, (), _at(29))
    assert halted.status == "pending"
    paper.apply_corporate_actions(s, account, (), datetime(2026, 12, 31, tzinfo=timezone.utc))
    assert halted.status == "rejected" and account.cash == D(1_000_000)


def test_strategy_waits_for_pending_order(s):
    account = paper.create_account(s, "quant", "KRW", D(1_000_000), False, None, "buy_and_hold", instrument_ids=[STOCK])
    first = run_strategy(s, account.id, paper.PAPER_COSTS, (), _at(14))
    assert [o["status"] for o in first["orders"]] == ["pending"]
    # 15일 장중 실행: 14일 종가가 최신이고 주문은 그대로 대기한다
    assert len(run_strategy(s, account.id, paper.PAPER_COSTS, (), _at(15, 1))["orders"]) == 1
    run_strategy(s, account.id, paper.PAPER_COSTS, (), _at(15))
    orders = paper.list_orders(s, account.id)
    assert orders[-1].status == "partially_filled" and orders[-1].price_date == date(2026, 12, 15)


def test_comparison_uses_common_days(client, s):
    upsert_bars(s, [_bar(d, p, p, ETF) for d, p in ((14, 100), (15, 105), (16, 110))])
    quant = paper.create_account(s, "quant", "KRW", D(1_000_000), False, None, "buy_and_hold", instrument_ids=[STOCK],
                                 comparison_group="quant")
    ai = paper.create_account(s, "ai", "KRW", D(1_000_000), False, None, comparison_group="ai")
    empty = paper.create_account(s, "fake", "KRW", D(1_000_000), True, None, comparison_group="ai")
    paper.create_account(s, "manual", "KRW", D(1_000_000), False, None)
    url = "/api/v1/paper/comparison"
    assert client.get(url).json()["accounts"] == []
    _order(s, quant, "buy", 100, _at(14))
    for day in (14, 15, 16):
        take_snapshots(s, (), _at(day))
    body = client.get(url).json()
    assert (body["start"], body["end"], body["days"]) == ("2026-12-14", "2026-12-16", 3)
    assert body["market"] == {"instrument_id": ETF, "return": "0.1"}
    first, second = body["accounts"]
    assert (first["comparison_group"], first["orders"], second["comparison_group"], second["orders"]) == ("quant", 1, "ai", 0)
    # 1000원에 낸 주문이 1100원 시가 + 슬리피지 5bp에 체결됐다
    assert D(first["avg_delay_cost"]) == D("0.10055") and D(first["return"]) == D("0.019928")
    assert D(first["market_excess_return"]) == D(first["return"]) - D("0.1") and second["return"] == "0"
    assert body["excluded"] == [{"account_id": str(empty.id), "name": "fake", "reason": "synthetic data"}]
    only = client.get(url, params={"account_id": str(ai.id)}).json()
    assert [a["name"] for a in only["accounts"]] == ["ai"]
    assert client.get(url, params={"account_id": str(ai.id), "currency": "USD"}).status_code == 400
    assert client.get(url, params={"account_id": "00000000-0000-0000-0000-000000000000"}).status_code == 404


def test_replay_account_moves_its_own_clock(client, s):
    """재생 계좌는 가상 시각까지의 일봉만 쓰고, 지나간 장에는 주문할 수 없으며, 일반 계좌와 섞이지 않는다."""
    def create(name, **extra):
        response = client.post("/api/v1/paper/accounts", json={
            "name": name, "currency": "KRW", "initial_cash": "1000000", "replay_start": "2026-12-14T09:30:00Z", **extra})
        assert response.status_code == 201, response.text
        return response.json()

    ai = create("replay-ai", comparison_group="ai")
    quant = create("replay-quant", comparison_group="quant", strategy="buy_and_hold", instrument_ids=[STOCK])
    normal = paper.create_account(s, "normal", "KRW", D(1_000_000), False, None, comparison_group="ai")

    def order(account_id, as_of, key=None, **extra):
        body = {"account_id": account_id, "instrument_id": STOCK, "side": "buy", "quantity": 100, "fill_timing": "next_open",
                "as_of": as_of, **extra}
        return client.post("/api/v1/paper/orders", json=body, headers={"Idempotency-Key": key} if key else {})

    first = order(ai["id"], "2026-12-14T10:00:00Z", "r1")
    assert first.status_code == 201 and first.json()["status"] == "pending" and D(first.json()["reference_price"]) == 1000
    # 다음에 열릴 장이 같으면 더 이른 시각의 주문이 늦게 도착해도 받는다
    assert order(ai["id"], "2026-12-14T09:45:00Z", "r2", quantity=1).json()["status"] == "pending"
    assert order(str(normal.id), "2026-12-14T10:00:00Z").status_code == 400
    assert client.post("/api/v1/paper/orders", json={"account_id": ai["id"], "instrument_id": STOCK, "side": "buy",
                                                     "quantity": 1}).status_code == 400
    assert client.post(f"/api/v1/paper/accounts/{quant['id']}/run-strategy").status_code == 400
    assert client.post(f"/api/v1/paper/accounts/{normal.id}/advance", json={"to": "2026-12-15T00:00:00Z"}).status_code == 400

    def advance(account_id, to):
        response = client.post(f"/api/v1/paper/accounts/{account_id}/advance", json={"to": to})
        assert response.status_code == 200, response.text
        return response.json()

    middle = advance(ai["id"], "2026-12-15T12:00:00Z")
    # 16일 종가(1300)가 이미 저장돼 있어도 15일 종가(1200)로 평가한다
    assert middle["replay_clock"].startswith("2026-12-15T12:00") and D(middle["positions"][0]["last_price"]) == 1200
    again = order(ai["id"], "2026-12-14T10:00:00Z", "r1")
    assert again.status_code == 200 and again.json()["status"] == "filled" and again.json()["price_date"] == "2026-12-15"
    late = order(ai["id"], "2026-12-14T10:00:00Z", "late")
    assert late.status_code == 409 and "already passed" in late.json()["detail"]["message"]
    assert advance(ai["id"], "2026-12-14T12:00:00Z")["replay_clock"] == middle["replay_clock"]
    for account in (ai, quant):
        advance(account["id"], "2026-12-16T12:00:00Z")
    assert client.post(f"/api/v1/paper/accounts/{ai['id']}/advance", json={"to": "2099-01-01T00:00:00Z"}).status_code == 400

    days = [p["date"] for p in client.get(f"/api/v1/paper/accounts/{quant['id']}/equity").json()["points"]]
    assert days == ["2026-12-14", "2026-12-15", "2026-12-16"]
    bought = client.get(f"/api/v1/paper/accounts/{quant['id']}/orders").json()[-1]
    assert bought["price_date"] == "2026-12-15" and bought["created_at"].startswith("2026-12-14T11:00")
    # 정기 작업은 재생 계좌를 건드리지 않고, 목록과 비교에서도 나뉜다
    assert take_snapshots(s, (), _at(16)) == 1
    assert [a["name"] for a in client.get("/api/v1/paper/accounts").json()] == ["normal"]
    assert len(client.get("/api/v1/paper/accounts", params={"replay": "true"}).json()) == 2
    compared = client.get("/api/v1/paper/comparison", params={"replay": "true"}).json()
    assert compared["days"] == 3 and {a["comparison_group"] for a in compared["accounts"]} == {"ai", "quant"}
    mixed = {"account_id": [ai["id"], str(normal.id)]}
    assert client.get("/api/v1/paper/comparison", params=mixed).status_code == 400


def test_replay_strategy_matches_day_by_day_run(client, s):
    """시계를 한 번에 옮기든 나눠 옮기든 결과가 같다."""
    results = []
    for name, stops in (("once", [16]), ("steps", [14, 15, 16])):
        account = paper.create_account(s, name, "KRW", D(1_000_000), False, None, "buy_and_hold", instrument_ids=[STOCK],
                                       replay_start=_at(14, 9))
        for day in stops:
            assert client.post(f"/api/v1/paper/accounts/{account.id}/advance",
                               json={"to": _at(day, 12).isoformat()}).status_code == 200
        points = client.get(f"/api/v1/paper/accounts/{account.id}/equity").json()["points"]
        results.append([(p["date"], p["equity"], p["cash"]) for p in points])
    assert results[0] == results[1] and len(results[0]) == 3
