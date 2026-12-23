"""장기 작업 큐 통합 테스트 (실제 PostgreSQL 필요): 등록·멱등·취소, worker 실행, 재시도, 임대 만료 인계와 소유권."""

import uuid

from sqlalchemy import text

from frontier_analytics.config import get_settings
from frontier_analytics.db import _session_factory
from frontier_analytics.job_worker import run_once
from frontier_analytics.jobs import service
from frontier_analytics.paper_trading import replay_comparison

URL = "/api/v1/jobs"
INGEST = {"kind": "ingest_instruments", "params": {"provider": "fixture"}}


def _work():
    return run_once(_session_factory(), get_settings())


def test_enqueue_idempotency_cancel_and_run(client):
    key = {"Idempotency-Key": "k1"}
    first = client.post(URL, json=INGEST, headers=key)
    again = client.post(URL, json=INGEST, headers=key)
    assert first.status_code == 202 and again.status_code == 200 and first.json()["id"] == again.json()["id"]
    assert client.post(URL, json={"kind": "run_strategy", "params": {"account_id": str(uuid.uuid4())}},
                       headers=key).status_code == 409
    assert _work() is True and _work() is False
    done = client.get(f"{URL}/{first.json()['id']}").json()
    assert done["status"] == "succeeded" and done["attempts"] == 1
    assert client.get(f"/api/v1/ingestion/runs/{done['result']['id']}").json()["status"] == "succeeded"
    assert client.post(f"{URL}/{done['id']}/cancel").status_code == 409

    waiting = client.post(URL, json=INGEST).json()
    assert client.post(f"{URL}/{waiting['id']}/cancel").json()["status"] == "cancelled"
    assert _work() is False
    assert [j["id"] for j in client.get(URL, params={"status": "cancelled"}).json()] == [waiting["id"]]


def test_backtest_job_stores_run_and_domain_error_is_final(client):
    client.post(URL, json=INGEST)
    client.post(URL, json={"kind": "ingest_daily_bars", "params": {
        "provider": "fixture", "instrument_ids": ["XKRX:005930"], "start": "2024-01-01", "end": "2025-12-31"}})
    params = {"instrument_id": "XKRX:005930", "strategy": "sma_cross", "start": "2024-01-01", "end": "2025-12-31",
              "data_source": "fixture-synthetic", "initial_cash": "10000000"}
    ok = client.post(URL, json={"kind": "backtest", "params": params}).json()
    bad = client.post(URL, json={"kind": "backtest", "params": {**params, "data_source": "none"}}).json()
    while _work():
        pass
    job = client.get(f"{URL}/{ok['id']}").json()
    metrics = client.get(f"/api/v1/backtests/{job['result']['id']}").json()["metrics"]
    assert {"win_rate", "expectancy", "excess_return"} <= set(metrics)
    failed = client.get(f"{URL}/{bad['id']}").json()
    assert failed["status"] == "failed" and failed["attempts"] == 1 and failed["error"].startswith("not_found")


def test_retry_lease_takeover_and_exhaustion(client):
    job_id = uuid.UUID(client.post(URL, json=INGEST).json()["id"])
    sessions = _session_factory()

    def sql(statement):
        with sessions() as s:
            s.execute(text(statement))
            s.commit()

    with sessions() as s:
        first = service.claim(s, 60)
    with sessions() as s:
        assert service.claim(s, 60) is None  # 임대 중에는 다른 worker가 가져가지 못한다
        assert service.finish(s, job_id, first.lease_token, error="x", retryable=True) == "queued"
        assert service.claim(s, 60) is None  # 재시도 대기 시간
    sql("UPDATE analytics_jobs SET run_after = now()")
    with sessions() as s:
        second = service.claim(s, 60)
    sql("UPDATE analytics_jobs SET lease_expires_at = now() - interval '1 second'")
    with sessions() as s:
        third = service.claim(s, 60)
    assert third.id == second.id and third.attempts == 3
    with sessions() as s:
        assert service.extend_lease(s, job_id, second.lease_token, 60) is False
        assert service.finish(s, job_id, second.lease_token, result={}) is None  # 임대를 잃은 worker
    sql("UPDATE analytics_jobs SET lease_expires_at = now() - interval '1 second'")
    with sessions() as s:
        assert service.claim(s, 60) is None
    assert client.get(f"{URL}/{job_id}").json()["status"] == "failed"


def test_expired_lease_cannot_be_extended_or_finished(client):
    """다른 worker가 이어받기 전이라도 만료된 임대는 되살리거나 결과를 저장할 수 없다. replay는 재실행 없이 failed."""
    replay = {"kind": "replay", "params": {
        "instrument_ids": ["XKRX:005930"], "start": "2025-01-01", "end": "2025-01-31", "data_source": "fixture-synthetic"}}
    job_id = uuid.UUID(client.post(URL, json=replay).json()["id"])
    sessions = _session_factory()
    with sessions() as s:
        job = service.claim(s, 60)
        assert service.extend_lease(s, job_id, job.lease_token, 60) is True
        s.execute(text("UPDATE analytics_jobs SET lease_expires_at = clock_timestamp() - interval '1 second'"))
        s.commit()
        assert service.extend_lease(s, job_id, job.lease_token, 60) is False
        assert service.finish(s, job_id, job.lease_token, result={"late": True}) is None
        assert service.claim(s, 60) is None
    done = client.get(f"{URL}/{job_id}").json()
    assert (done["status"], done["attempts"], done["result"]) == ("failed", 1, None)


def test_strategy_comparison_reuses_accounts_after_interruption(client, monkeypatch):
    client.post("/api/v1/ingestion/instruments", json=INGEST["params"])
    client.post("/api/v1/ingestion/daily-bars", json={
        "provider": "fixture", "instrument_ids": ["XKRX:005930"], "start": "2024-10-01", "end": "2025-02-14"})
    sessions = _session_factory()
    with sessions() as session:
        # 요청한 시세가 없는 마지막 날에 다른 출처의 가격이 있어도 평가에는 섞이지 않는다.
        session.execute(text("""
            INSERT INTO daily_bars (instrument_id, trade_date, open, high, low, close, volume, currency,
                                    adjusted, source, available_at, observed_at, revision)
            SELECT instrument_id, DATE '2025-02-18', open*10, high*10, low*10, close*10, volume, currency,
                   adjusted, 'another-source', TIMESTAMPTZ '2025-02-18T07:00Z', observed_at, 1
            FROM daily_bars WHERE trade_date = '2025-02-14' AND instrument_id = 'XKRX:005930'
        """))
        session.commit()
    body = {"kind": "replay_strategy_comparison", "params": {
        "currency": "KRW", "start": "2025-01-01", "end": "2025-02-18", "data_source": "fixture-synthetic",
        "initial_cash": "10000000", "instrument_ids": ["XKRX:005930"], "allow_synthetic": True,
        "strategies": [{"name": "기준", "strategy": "buy_and_hold"}, {"name": "모멘텀", "strategy": "momentum"}],
    }}
    key = {"Idempotency-Key": "strategy-comparison"}
    endpoint = "/api/v1/replay/strategy-comparisons"
    request = client.post(endpoint, json=body["params"], headers=key)
    job_id = request.json()["id"]
    assert request.status_code == 202 and client.post(URL, json=body, headers=key).json()["id"] == job_id
    assert client.post(endpoint, json=body["params"], headers=key).status_code == 200

    original_advance = replay_comparison.advance
    advanced = []

    def interrupt_once(session, account_id, *args):
        if advanced:
            raise ConnectionError("작업 중단 재현")
        advanced.append(str(account_id))
        return original_advance(session, account_id, *args)

    replay_accounts = "/api/v1/paper/accounts"
    with monkeypatch.context() as patch:
        patch.setattr(replay_comparison, "advance", interrupt_once)
        assert _work()
    assert client.get(f"{URL}/{job_id}").json()["status"] == "queued"
    created = client.get(replay_accounts, params={"replay": "true"}).json()
    assert len(created) == 2
    ids = {row["id"] for row in created}
    with sessions() as session:
        session.execute(text("UPDATE analytics_jobs SET run_after = now() WHERE id = :id"), {"id": job_id})
        session.commit()

    assert _work()
    done = client.get(f"{URL}/{job_id}").json()
    assert done["status"] == "succeeded" and done["attempts"] == 2
    report = done["result"]
    assert report["synthetic"] is True and report["comparison"]["days"] > 20
    assert {case["account_id"] for case in report["cases"]} == ids
    assert {row["start_equity"] for row in report["comparison"]["accounts"]} == {"10000000"}
    assert client.get(replay_accounts).json() == []
    assert {row["id"] for row in client.get(replay_accounts, params={"replay": "true"}).json()} == ids
    benchmark_id = report["cases"][0]["account_id"]
    positions = client.get(f"{replay_accounts}/{benchmark_id}").json()["positions"]
    assert positions[0]["price_date"] == "2025-02-14"
    orders = client.get(f"{replay_accounts}/{benchmark_id}/orders").json()
    assert any(order["status"] in {"filled", "partially_filled"} for order in orders)
    assert all(order["price_source"] == "fixture-synthetic" for order in orders if order["price_source"] is not None)


def test_strategy_comparison_rejects_synthetic_without_opt_in(client):
    params = {"currency": "KRW", "start": "2025-01-01", "end": "2025-02-18", "data_source": "fixture-synthetic",
              "initial_cash": 10000, "instrument_ids": ["XKRX:005930"],
              "strategies": [{"name": "기준", "strategy": "buy_and_hold"}, {"name": "모멘텀", "strategy": "momentum"}]}
    job_id = client.post(URL, json={"kind": "replay_strategy_comparison", "params": params}).json()["id"]
    assert _work()
    done = client.get(f"{URL}/{job_id}").json()
    assert done["status"] == "failed" and "allow_synthetic" in done["error"]
    assert client.get("/api/v1/paper/accounts", params={"replay": "true"}).json() == []
