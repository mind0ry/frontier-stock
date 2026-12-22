"""경제지표 통합 테스트 (실제 PostgreSQL 필요): 수집 작업, 재수집 중복 없음, 시점 필터, 합성 자료 기본 제외."""

from frontier_analytics.config import get_settings
from frontier_analytics.db import _session_factory
from frontier_analytics.job_worker import run_once


def _ingest(client):
    assert client.post("/api/v1/jobs", json={"kind": "ingest_macro", "params": {"provider": "fixture", "lookback_days": 500}}).status_code == 202
    assert run_once(_session_factory(), get_settings()) is True
    job = client.get("/api/v1/jobs").json()[0]
    assert job["status"] == "succeeded", job
    return client.get(f"/api/v1/ingestion/runs/{job['result']['id']}").json()


def test_ingest_and_point_in_time(client):
    first = _ingest(client)
    assert first["rows_stored"] == first["rows_received"] > 400
    assert _ingest(client)["rows_stored"] <= 2  # 날짜가 바뀌면 하루치가 늘 수 있다
    assert client.get("/api/v1/macro").json() == []
    rows = client.get("/api/v1/macro", params={"include_synthetic": "true"}).json()
    assert [r["series_id"] for r in rows] == ["KR_BASE_RATE", "KR_CPI"]
    assert float(rows[0]["value"]) == 2.5 and rows[1]["yoy"] is not None and rows[0]["synthetic"] is True
    params = {"include_synthetic": "true", "as_of": "2020-01-01T00:00:00Z"}
    assert client.get("/api/v1/macro", params=params).json() == []
    assert client.get("/api/v1/macro", params={"as_of": "2026-01-01T00:00:00"}).status_code == 400
