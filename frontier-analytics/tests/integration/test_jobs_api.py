"""장기 작업 큐 통합 테스트 (실제 PostgreSQL 필요): 등록·멱등·취소, worker 실행, 재시도, 임대 만료 인계와 소유권."""

import uuid

from sqlalchemy import text

from frontier_analytics.config import get_settings
from frontier_analytics.db import _session_factory
from frontier_analytics.job_worker import run_once
from frontier_analytics.jobs import service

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
