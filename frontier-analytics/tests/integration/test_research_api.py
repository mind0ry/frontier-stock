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
    assert sum(r["days"] for r in run["metrics"]["by_regime"].values()) == run["metrics"]["days"] - 1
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
    assert ctx["synthetic"] is True and ctx["bars_used"] == 80 and ctx["asset_type"] == "stock"
    assert ctx["last_trade_date"] <= "2025-06-30"
    assert {"return_1d", "return_20d", "sma_60", "volume_vs_avg_20"} <= set(ctx["indicators"])
    assert all(e["trade_date"] <= "2025-06-30" for e in ctx["recent_events"])
    assert client.get(url, params={"as_of": "2025-06-30T12:00:00"}).status_code == 400


def test_walk_forward_run(client):
    _seed_bars(client, start="2022-01-01", end="2025-12-31")
    body = {
        "instrument_id": "XKRX:005930",
        "strategy": "sma_cross",
        "param_grid": {"short_window": [10, 20], "long_window": [50, 100]},
        "start": "2022-01-01",
        "end": "2025-12-31",
        "data_source": SOURCE,
        "train_bars": 252,
        "test_bars": 63,
    }
    run = client.post("/api/v1/backtests/walk-forward", json=body).json()
    assert run["kind"] == "walk_forward" and run["metrics"]["trials"] == 4
    assert run["metrics"]["windows"] == len(run["metrics"]["windows_detail"]) >= 10
    bad = client.post("/api/v1/backtests/walk-forward", json={**body, "param_grid": {"short_window": [100], "long_window": [50]}})
    assert bad.status_code == 400


def test_replay_publishes_time_ordered_events(client):
    from frontier_analytics.db import _session_factory
    from frontier_analytics.events.publisher import publish_batch

    _seed_bars(client)
    events = client.get("/api/v1/events?instrument_id=XKRX:005930&limit=1000").json()
    body = {"instrument_ids": ["XKRX:005930"], "start": "2024-01-01", "end": "2025-12-31", "data_source": SOURCE}
    preview = client.post("/api/v1/replay/runs", json={**body, "publish": False}).json()
    assert preview["status"] == "planned" and preview["events_total"] == len(events)
    run = client.post("/api/v1/replay/runs", json=body).json()
    assert run["status"] == "published"
    as_ofs = [f["as_of"] for f in run["timeline"]]
    assert as_ofs == sorted(as_ofs)
    received = []

    def core(request: httpx.Request) -> httpx.Response:
        import json

        received.append(json.loads(request.content))
        return httpx.Response(202, json={})

    with httpx.Client(base_url="http://core", transport=httpx.MockTransport(core)) as http:
        with _session_factory()() as session:
            publish_batch(session, http, batch_size=5000)
    replayed = [r for r in received if r["mode"] == "replay"]
    assert len(replayed) == len(events) and all(r["replay_run_id"] == run["id"] for r in replayed)
    assert {r["event_id"] for r in replayed}.isdisjoint({e["event_id"] for e in events})


def test_portfolio_backtest_and_strategy_accounts(client):
    _seed_bars(client, ids=("XKRX:005930", "XKRX:000660"), start="2025-01-01", end="2026-12-31")
    body = {"instrument_ids": ["XKRX:005930", "XKRX:000660"], "strategy": "sma_cross",
            "params": {"short_window": 5, "long_window": 20}, "start": "2025-01-01", "end": "2026-12-31",
            "data_source": SOURCE, "rebalance_every": 5}
    run = client.post("/api/v1/backtests/portfolio", json=body).json()
    assert run["kind"] == "portfolio" and run["metrics"]["days"] > 300 and "total_return" in run["benchmark_metrics"]

    accounts = []
    for name, strategy, params in (("sma", "sma_cross", {"short_window": 5, "long_window": 20}), ("hold", "buy_and_hold", {})):
        accounts.append(client.post("/api/v1/paper/accounts", json={
            "name": f"strategy-{name}", "currency": "KRW", "initial_cash": "10000000", "allow_synthetic": True,
            "strategy": strategy, "strategy_params": params, "instrument_ids": ["XKRX:005930", "XKRX:000660"],
            "data_source": SOURCE}).json())
    hold_id = accounts[1]["id"]
    first = client.post(f"/api/v1/paper/accounts/{hold_id}/run-strategy").json()
    assert first["orders"] and all(o["status"] == "pending" for o in first["orders"])
    again = client.post(f"/api/v1/paper/accounts/{hold_id}/run-strategy").json()
    # 같은 기준일 재실행: 새 주문은 기록되지 않고 기존 대기 주문을 돌려준다.
    assert {o["order_id"] for o in again["orders"]} == {o["order_id"] for o in first["orders"]}
    assert len(client.get(f"/api/v1/paper/accounts/{hold_id}/orders").json()) == len(first["orders"])
    listed = client.get("/api/v1/paper/accounts").json()
    assert all(a["performance"]["closed_trades"] == 0 for a in listed)
    assert {a["name"] for a in listed} >= {"strategy-sma", "strategy-hold"}
    bad = client.post("/api/v1/paper/accounts", json={"name": "bad", "currency": "KRW", "initial_cash": "1",
                                                      "strategy": "sma_cross", "strategy_params": {"short_window": 9, "long_window": 3},
                                                      "instrument_ids": ["XKRX:005930"]})
    assert bad.status_code == 400
