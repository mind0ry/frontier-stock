"""재무 데이터 통합 테스트 (실제 PostgreSQL 필요): 수집 작업, 재수집 중복 없음, 시점 필터, 정정 보고서, Market Context 포함."""

from dataclasses import replace
from datetime import date, datetime, timezone
from decimal import Decimal

from frontier_analytics.config import get_settings
from frontier_analytics.db import _session_factory
from frontier_analytics.fundamentals.service import store
from frontier_analytics.job_worker import run_once
from frontier_analytics.normalization.bars import normalize_daily_bar
from frontier_analytics.providers.fixture import FixtureProvider
from frontier_analytics.storage.adjustments import Adjustment, store as store_adjustments
from frontier_analytics.storage.market_data import upsert_bars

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


def test_valuation_uses_known_reports_and_rebases_shares(client):
    client.post("/api/v1/ingestion/instruments", json={"provider": "fixture"})
    instrument = "XKRX:005930"
    source = "test-financials"
    now = datetime(2026, 12, 21, 10, tzinfo=timezone.utc)
    provider = FixtureProvider(now)
    reports = provider.fetch_financials([instrument], date(2025, 9, 1))
    selected = {(2025, 9): 30, (2025, 12): 60, (2026, 9): 50}
    reports = [replace(r, source=source, values={"net_income": Decimal(selected[r.period_end.year, r.months]),
                                                "equity": Decimal(400)}, shares_outstanding=100)
               for r in reports if (r.period_end.year, r.months) in selected]
    # 이미 저장된 보고서의 재무 수치는 보존하면서 같은 접수번호의 주식 수만 뒤늦게 채운다.
    latest = reports[-1]
    before = replace(latest, shares_outstanding=None, values={**latest.values, "net_income": Decimal(40)})
    with _session_factory()() as s:
        assert store(s, [before]) == 1
        assert store(s, reports) == 3
        assert store(s, reports) == 0
        for trade_day, close in [(date(2026, 10, 1), 8), (date(2026, 12, 21), 4)]:
            at = datetime.combine(trade_day, now.time(), timezone.utc)
            upsert_bars(s, [normalize_daily_bar(instrument_id=instrument, trade_date=trade_day, open=close, high=close,
                                               low=close, close=close, volume=100, currency="KRW", adjusted=False,
                                               source="test-prices", available_at=at, observed_at=at)])
        store_adjustments(s, instrument, "test-prices", [Adjustment(date(2026, 12, 1), Decimal("0.5"))])
        s.commit()

    path = f"/api/v1/instruments/{instrument}/context"
    old = client.get(path, params={"as_of": "2026-10-10T00:00:00Z"}).json()["valuation"]
    assert (old["shares_period_end"], old["shares_outstanding"]) == ("2025-12-31", 100)
    valuation = client.get(path, params={"as_of": now.isoformat()}).json()["valuation"]
    assert (valuation["reported_shares"], valuation["shares_outstanding"]) == (100, 200)
    assert valuation["market_cap"] == "800" and valuation["net_income_ttm"] == "70"
    assert valuation["pbr"] == "2" and valuation["per"] == "11.4286"

    with _session_factory()() as s:
        changed = replace(latest, report_id="amended", shares_cover_company=False, available_at=now)
        assert store(s, [changed]) == 1
        s.commit()
    partial = client.get(path, params={"as_of": now.isoformat()}).json()["valuation"]
    assert not partial["company_wide"] and partial["market_cap"] == "800"
    assert partial["per"] is None and partial["pbr"] is None
