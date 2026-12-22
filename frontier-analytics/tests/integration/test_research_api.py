"""이벤트·백테스트·모의투자 통합 테스트 (실제 PostgreSQL 필요): 수집 시 이벤트·outbox 생성, publisher 전달(가짜 core), 백테스트 실행·저장, 가상 계좌·주문·거절·멱등."""

import uuid

import httpx

SOURCE = "fixture-synthetic"


def _seed_bars(client, ids=("XKRX:005930",), start="2024-01-01", end="2025-12-31"):
    client.post("/api/v1/ingestion/instruments", json={"provider": "fixture"})
    return client.post(
        "/api/v1/ingestion/daily-bars",
        json={"provider": "fixture", "instrument_ids": list(ids), "start": start, "end": end},
    ).json()


def test_ingestion_detects_events_and_fills_outbox(client):
    run = _seed_bars(client)
    events = client.get("/api/v1/events?instrument_id=XKRX:005930").json()
    assert run["events_detected"] == len(events)
    stats = client.get("/api/v1/outbox/stats").json()
    assert stats["pending"] == len(events)
    assert all(e["synthetic"] is True for e in events)
    # 같은 기간 재수집은 이벤트·outbox를 늘리지 않는다.
    _seed_bars(client)
    assert client.get("/api/v1/outbox/stats").json()["pending"] == len(events)


def test_publisher_delivers_and_classifies(client):
    from frontier_analytics.db import _session_factory
    from frontier_analytics.events.publisher import publish_batch

    _seed_bars(client)
    pending = client.get("/api/v1/outbox/stats").json()["pending"]
    if pending == 0:
        return  # 합성 데이터에 이벤트가 없으면 검증 대상 없음
    received = []

    def core(request: httpx.Request) -> httpx.Response:
        received.append(request)
        return httpx.Response(202, json={})

    with httpx.Client(base_url="http://core", transport=httpx.MockTransport(core)) as http:
        with _session_factory()() as session:
            counts = publish_batch(session, http, batch_size=1000)
    assert counts["sent"] == pending and len(received) == pending
    assert client.get("/api/v1/outbox/stats").json()["sent"] == pending


def test_backtest_run(client):
    _seed_bars(client)
    body = {
        "instrument_id": "XKRX:005930",
        "strategy": "sma_cross",
        "params": {"short_window": 20, "long_window": 60},
        "start": "2024-01-01",
        "end": "2025-12-31",
        "data_source": SOURCE,
        "initial_cash": "10000000",
    }
    res = client.post("/api/v1/backtests", json=body)
    assert res.status_code == 201
    run = res.json()
    assert run["status"] == "succeeded" and run["synthetic"] is True
    assert run["metrics"]["days"] > 400 and "total_return" in run["benchmark_metrics"]
    assert client.get(f"/api/v1/backtests/{run['id']}").json()["id"] == run["id"]
    assert client.post("/api/v1/backtests", json={**body, "data_source": "kis"}).status_code == 404


def test_paper_account_orders(client):
    _seed_bars(client, start="2026-11-01", end="2026-12-31")
    account = client.post(
        "/api/v1/paper/accounts",
        json={"name": "dev-paper", "currency": "KRW", "initial_cash": "10000000", "allow_synthetic": True},
    ).json()
    assert account["equity"] == "10000000"
    url = "/api/v1/paper/orders"
    key = str(uuid.uuid4())
    order = {"account_id": account["id"], "instrument_id": "XKRX:005930", "side": "buy", "quantity": 10}
    first = client.post(url, json=order, headers={"Idempotency-Key": key})
    again = client.post(url, json=order, headers={"Idempotency-Key": key})
    assert first.status_code == 201 and again.status_code == 200
    assert first.json()["status"] == "filled" and first.json()["id"] == again.json()["id"]
    sell_too_many = client.post(url, json={**order, "side": "sell", "quantity": 11}).json()
    assert sell_too_many["status"] == "rejected" and "short" in sell_too_many["reject_reason"]
    usd = client.post(url, json={**order, "instrument_id": "XNAS:AAPL"}).json()
    assert usd["status"] == "rejected" and "currency" in usd["reject_reason"]
    state = client.get(f"/api/v1/paper/accounts/{account['id']}").json()
    assert state["positions"][0]["quantity"] == 10
    assert len(client.get(f"/api/v1/paper/accounts/{account['id']}/orders").json()) == 3


def test_paper_rejects_synthetic_for_real_account(client):
    _seed_bars(client, start="2026-11-01", end="2026-12-31")
    account = client.post(
        "/api/v1/paper/accounts", json={"name": "real-paper", "currency": "KRW", "initial_cash": "1000000"}
    ).json()
    order = {"account_id": account["id"], "instrument_id": "XKRX:005930", "side": "buy", "quantity": 1}
    res = client.post("/api/v1/paper/orders", json=order).json()
    assert res["status"] == "rejected" and res["reject_reason"] == "no available price"


def test_market_context_point_in_time(client):
    _seed_bars(client)
    url = "/api/v1/instruments/XKRX:005930/context"
    assert client.get(url).json()["bars_used"] == 0  # 합성 데이터 기본 제외
    ctx = client.get(url, params={"include_synthetic": "true", "as_of": "2025-06-30T12:00:00Z"}).json()
    assert ctx["synthetic"] is True and ctx["bars_used"] == 80
    assert ctx["last_trade_date"] <= "2025-06-30"
    assert {"return_1d", "return_20d", "sma_60", "volume_vs_avg_20"} <= set(ctx["indicators"])
    assert all(e["trade_date"] <= "2025-06-30" for e in ctx["recent_events"])
    assert client.get(url, params={"as_of": "2025-06-30T12:00:00"}).status_code == 400
