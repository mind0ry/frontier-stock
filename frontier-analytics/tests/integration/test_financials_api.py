"""재무 데이터 통합 테스트 (실제 PostgreSQL 필요): 수집 작업, 재수집 중복 없음, 시점 필터, 정정 보고서, Market Context 포함."""

from dataclasses import replace
from datetime import date, datetime, timezone
from decimal import Decimal

from frontier_analytics.config import get_settings
from frontier_analytics.db import _session_factory
from frontier_analytics.fundamentals.service import store
from frontier_analytics.job_worker import run_once
from frontier_analytics.providers.fixture import FixtureProvider

URL = "/api/v1/instruments/XKRX:005930/financials"
SYNTHETIC = {"include_synthetic": "true"}


def _ingest(client):
    body = {"kind": "ingest_financials", "params": {"provider": "fixture", "instrument_ids": ["XKRX:005930"], "years": 2}}
    assert client.post("/api/v1/jobs", json=body).status_code == 202
    assert run_once(_session_factory(), get_settings()) is True
    job = client.get("/api/v1/jobs").json()[0]
    assert job["status"] == "succeeded", job
    return client.get(f"/api/v1/ingestion/runs/{job['result']['id']}").json()


def test_ingest_point_in_time_and_context(client):
    client.post("/api/v1/ingestion/instruments", json={"provider": "fixture"})
    first = _ingest(client)
    assert first["rows_stored"] == first["rows_received"] > 4
    assert _ingest(client)["rows_stored"] == 0

    assert client.get(URL).json() == []
    reports = client.get(URL, params=SYNTHETIC).json()
    assert [r["period_end"] for r in reports] == sorted((r["period_end"] for r in reports), reverse=True)
    newest = reports[0]
    before = client.get(URL, params={**SYNTHETIC, "as_of": "2000-01-01T00:00:00Z"}).json()
    assert before == []

    context = client.get("/api/v1/instruments/XKRX:005930/context", params=SYNTHETIC).json()
    assert context["financials"][0] == newest and context["financials"][-1]["months"] == 12


def test_amended_report_replaces_only_after_it_was_filed(client):
    client.post("/api/v1/ingestion/instruments", json={"provider": "fixture"})
    original = FixtureProvider(datetime(2026, 12, 1, tzinfo=timezone.utc)).fetch_financials(["XKRX:005930"], date(2026, 9, 1))[0]
    amended = replace(original, report_id="amended", values={**original.values, "revenue": Decimal(7)},
                      available_at=datetime(2026, 11, 20, tzinfo=timezone.utc))
    with _session_factory()() as session:
        assert store(session, [original, amended]) == 2
        session.commit()

    def revenue(as_of):
        (row,) = client.get(URL, params={**SYNTHETIC, "as_of": as_of}).json()
        return Decimal(row["revenue"])

    assert revenue("2026-11-19T00:00:00Z") == original.values["revenue"]
    assert revenue("2026-11-21T00:00:00Z") == Decimal(7)
