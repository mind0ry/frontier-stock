"""정기 작업 통합 테스트 (실제 PostgreSQL 필요): 일정 등록·검증, 회차당 1회 등록, 파이프라인 실행 후 평가액 기록·벤치마크."""

from datetime import datetime, timedelta, timezone

from frontier_analytics.config import get_settings
from frontier_analytics.db import session_factory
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

    sessions = session_factory()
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


def test_calendar_schedule_skips_holidays(client):
    url = "/api/v1/job-schedules/daily-close"
    body = {"kind": "daily_pipeline", "params": {"provider": "fixture"}, "local_time": "18:30", "calendar": "XKRX", "enabled": True}
    assert client.put(url, json=body).json()["calendar"] == "XKRX"
    assert client.put(url, json={**body, "timezone": "America/New_York"}).status_code == 422
    due = datetime(2026, 12, 24, 9, 30, tzinfo=timezone.utc)  # 목요일 18:30 KST
    with session_factory()() as s:
        s.get(JobSchedule, "daily-close").next_run_at = due
        s.commit()
        assert enqueue_due(s, due) == 1
        assert s.get(JobSchedule, "daily-close").next_run_at == datetime(2026, 12, 28, 9, 30, tzinfo=timezone.utc)
    # 장중 반복: 10:00 회차 뒤에는 같은 날 10:15
    repeated = client.put("/api/v1/job-schedules/disclosures", json={
        "kind": "ingest_news", "params": {"provider": "fixture", "lookback_days": 0}, "local_time": "08:00", "calendar": "XKRX",
        "repeat_minutes": 15, "until_time": "18:30", "enabled": True})
    assert repeated.status_code == 201 and repeated.json()["repeat_minutes"] == 15, repeated.text
    assert client.put("/api/v1/job-schedules/disclosures", json={**repeated.json(), "until_time": None}).status_code == 422
    ten = datetime(2026, 12, 24, 1, 0, tzinfo=timezone.utc)
    with session_factory()() as s:
        s.get(JobSchedule, "disclosures").next_run_at = ten
        s.commit()
        assert enqueue_due(s, ten) == 1
        assert s.get(JobSchedule, "disclosures").next_run_at == datetime(2026, 12, 24, 1, 15, tzinfo=timezone.utc)
    # 달력 없이 다시 저장하면 요일만 보는 일정으로 돌아간다
    assert client.put(url, json={k: v for k, v in body.items() if k != "calendar"}).json()["calendar"] is None
