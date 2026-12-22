"""정기 작업 통합 테스트 (실제 PostgreSQL 필요): 일정 등록·검증, 회차당 1회 등록, 파이프라인 실행 후 평가액 기록·벤치마크."""

from datetime import timedelta

from frontier_analytics.config import get_settings
from frontier_analytics.db import _session_factory
from frontier_analytics.job_worker import run_once
from frontier_analytics.jobs.schedules import JobSchedule, enqueue_due

URL = "/api/v1/job-schedules/daily-kr"
IDS = ["XKRX:005930", "XKRX:000660"]


def test_schedule_runs_pipeline_and_records_equity(client):
    client.post("/api/v1/ingestion/instruments", json={"provider": "fixture"})
    account = client.post("/api/v1/paper/accounts", json={
        "name": "hold", "currency": "KRW", "initial_cash": "10000000", "allow_synthetic": True,
        "strategy": "buy_and_hold", "instrument_ids": IDS}).json()
    body = {"kind": "daily_pipeline", "params": {"provider": "fixture", "lookback_days": 30}, "local_time": "07:30",
            "enabled": True}
    created = client.put(URL, json=body)
    assert created.status_code == 201 and created.json()["next_run_at"]
    assert client.put(URL, json=body).status_code == 200
    assert client.put(URL, json={**body, "params": {}}).status_code == 422

    sessions = _session_factory()
    with sessions() as s:
        due = s.get(JobSchedule, "daily-kr").next_run_at
        assert enqueue_due(s, due - timedelta(minutes=1)) == 0
        assert enqueue_due(s, due) == 1
        assert enqueue_due(s, due) == 0
    assert run_once(sessions, get_settings()) is True
    job = client.get("/api/v1/jobs").json()[0]
    assert job["status"] == "succeeded" and job["result"]["snapshots"] == 1
    assert {o["instrument_id"] for o in job["result"]["strategies"][0]["orders"]} == set(IDS)

    history = client.get(f"/api/v1/paper/accounts/{account['id']}/equity").json()
    assert len(history["points"]) == 1
    assert history["points"][0]["benchmark_equity"] == history["points"][0]["equity"]
    assert history["metrics"]["excess_return"] == 0

    client.put(URL, json={**body, "enabled": False})
    with sessions() as s:
        assert enqueue_due(s, due + timedelta(days=30)) == 0
