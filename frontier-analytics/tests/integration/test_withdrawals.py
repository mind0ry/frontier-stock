"""입출금 기록 통합 테스트: 현금 차감, 입출금에 흔들리지 않는 수익률, 중복 요청, 거절, 보유 종목 공시 조회 (실제 PostgreSQL 필요)."""

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import text

from frontier_analytics.db import session_factory
from frontier_analytics.paper_trading.models import PaperAccount
from frontier_analytics.paper_trading.reserve import deposit, withdraw
from frontier_analytics.paper_trading.snapshots import take_snapshots

NOW = datetime(2026, 12, 21, 11, tzinfo=timezone.utc)
STOCK = "XKRX:005930"


@pytest.fixture
def account(client, migrated_db):
    """현금 600만 원 + 1만 원짜리 400주. 종가는 날마다 10%씩 오른다: 10000 → 11000 → 12100."""
    created = client.post("/api/v1/paper/accounts", json={"name": "출금", "currency": "KRW", "initial_cash": "10000000",
                                                         "comparison_group": "quant"}).json()["id"]
    with migrated_db.begin() as conn:
        conn.execute(text("INSERT INTO instruments (instrument_id, exchange, symbol, name, currency, asset_type, is_active, external_ids, source) "
                          "VALUES (:i, 'XKRX', '005930', '삼성전자', 'KRW', 'stock', true, '{}', 'kis')"), {"i": STOCK})
        conn.execute(text("INSERT INTO daily_bars (instrument_id, trade_date, open, high, low, close, volume, currency, adjusted, source, "
                          "available_at, observed_at, revision) VALUES (:i, :d, :c, :c, :c, :c, 1000000, 'KRW', false, 'kis', :a, now(), 1)"),
                     [{"i": STOCK, "d": (NOW + timedelta(days=n)).date(), "c": c, "a": NOW + timedelta(days=n, hours=-3)}
                      for n, c in enumerate((10000, 11000, 12100))])
        conn.execute(text("UPDATE paper_accounts SET cash = 6000000 WHERE id = :i"), {"i": created})
        conn.execute(text("INSERT INTO paper_positions (account_id, instrument_id, quantity, avg_price) VALUES (:a, :i, 400, 10000)"),
                     {"a": created, "i": STOCK})
    return created


def _snapshot(day):
    with session_factory()() as session:
        take_snapshots(session, (), NOW + timedelta(days=day))


def _withdraw(account, amount, day, key=None):
    with session_factory()() as session:
        return withdraw(session, uuid.UUID(account), amount, None, (), key, NOW + timedelta(days=day))[1].id


def test_withdrawal_does_not_look_like_a_loss(client, account):
    _snapshot(0)
    client.put(f"/api/v1/paper/accounts/{account}/reserve", json={"amount": "5200000"})
    _snapshot(1)  # 주식 440만, 평가액 1040만: +4%
    first = _withdraw(account, None, 1, "k")
    # 같은 키로 다시 와도 한 번만 뺀다
    assert _withdraw(account, None, 1, "k") == first
    _snapshot(1)
    _snapshot(2)  # 남은 520만 중 주식이 484만: 564만
    history = client.get(f"/api/v1/paper/accounts/{account}/equity").json()
    assert [float(p["equity"]) for p in history["points"]] == [10_000_000, 5_200_000, 5_640_000]
    assert [float(p["adjusted_equity"]) for p in history["points"]] == [10_000_000, 10_400_000, 11_280_000]
    assert [float(p["withdrawn"]) for p in history["points"]] == [0, 5_200_000, 5_200_000]
    assert history["metrics"]["return_since_first_snapshot"] == 0.128 and history["metrics"]["max_drawdown"] == 0
    compared = client.get("/api/v1/paper/comparison").json()["accounts"][0]
    assert float(compared["return"]) == 0.128 and compared["max_drawdown"] == 0
    with session_factory()() as session:
        saved = session.get(PaperAccount, uuid.UUID(account))
        assert (saved.cash, saved.reserved_cash, saved.withdrawn, saved.flow_factor) == (800_000, 0, 5_200_000, 2)


def test_deposit_does_not_look_like_a_gain(client, account):
    _snapshot(0)
    with session_factory()() as session:
        deposit(session, uuid.UUID(account), 10_000_000, None, (), "d", NOW)
        assert deposit(session, uuid.UUID(account), 10_000_000, None, (), "d", NOW)[0].cash == 16_000_000
    _snapshot(0)
    _snapshot(1)  # 2000만 → 주식 400만이 10% 올라 2040만: +2%
    history = client.get(f"/api/v1/paper/accounts/{account}/equity").json()
    assert [float(p["equity"]) for p in history["points"]] == [20_000_000, 20_400_000]
    assert [round(float(p["adjusted_equity"])) for p in history["points"]] == [10_000_000, 10_200_000]
    assert float(history["points"][1]["withdrawn"]) == -10_000_000
    url = f"/api/v1/paper/accounts/{account}"
    done = client.post(f"{url}/deposits", json={"amount": "500000"}, headers={"Idempotency-Key": "z"}).json()
    assert (done["kind"], done["account"]["withdrawn"]) == ("deposit", "-10500000")
    # 같은 키를 출금에 쓰면 거절한다
    assert client.post(f"{url}/withdrawals", json={"amount": "500000"}, headers={"Idempotency-Key": "z"}).status_code == 409
    assert client.post(f"{url}/deposits", json={"amount": "-1"}).status_code == 422
    flows = client.get(f"{url}/cash-flows").json()
    assert [(f["kind"], f["amount"]) for f in flows] == [("deposit", "500000"), ("deposit", "10000000")]
    assert float(flows[1]["equity_before"]) == 10_000_000
    assert client.get("/api/v1/paper/accounts/00000000-0000-0000-0000-000000000001/cash-flows").status_code == 404


def test_withdrawal_api_and_refusals(client, account):
    url = f"/api/v1/paper/accounts/{account}/withdrawals"
    assert client.post(url, json={}).status_code == 400  # 잡아 둔 금액이 없다
    assert client.post(url, json={"amount": "6000001"}).status_code == 400  # 현금보다 많다
    assert client.post(url, json={"amount": "0"}).status_code == 422
    done = client.post(url, json={"amount": "1000000", "note": "생활비"}, headers={"Idempotency-Key": "a"})
    assert done.status_code == 201 and done.json()["amount"] == "1000000" and done.json()["account"]["withdrawn"] == "1000000"
    assert client.post(url, json={"amount": "2000000"}, headers={"Idempotency-Key": "a"}).status_code == 409
    assert client.post("/api/v1/paper/accounts/00000000-0000-0000-0000-000000000001/withdrawals", json={"amount": "1"}).status_code == 404
    empty = client.post("/api/v1/paper/accounts", json={"name": "현금", "currency": "KRW", "initial_cash": "100"}).json()["id"]
    assert client.post(f"/api/v1/paper/accounts/{empty}/withdrawals", json={"amount": "100"}).status_code == 400  # 전액


def test_news_of_held_stocks_only(client, account, migrated_db):
    with migrated_db.begin() as conn:
        conn.execute(text("INSERT INTO instruments (instrument_id, exchange, symbol, name, currency, asset_type, is_active, external_ids, source) "
                          "VALUES ('XKRX:000660', 'XKRX', '000660', 'SK하이닉스', 'KRW', 'stock', true, '{}', 'kis')"))
        for n in range(6):
            item, stock = uuid.uuid4(), STOCK if n == 0 else "XKRX:000660"
            conn.execute(text("INSERT INTO news_items (id, kind, source, external_id, title, url, publisher, category, case_id, published_at, "
                              "date_only, available_at, observed_at, synthetic) VALUES (:id, 'disclosure', 'opendart', :x, :t, 'u', 'p', 'capital', "
                              ":id, :a, true, :a, now(), false)"), {"id": item, "x": str(n), "t": f"공시{n}", "a": NOW + timedelta(minutes=n)})
            conn.execute(text("INSERT INTO news_item_instruments VALUES (:id, :i)"), {"id": item, "i": stock})
    titles = [n["title"] for n in client.get("/api/v1/news", params={"held": "true", "limit": 3}).json()]
    # 다른 종목의 새 공시가 많아도 보유 종목의 공시를 놓치지 않는다
    assert titles == ["공시0"] and len(client.get("/api/v1/news", params={"limit": 3}).json()) == 3
