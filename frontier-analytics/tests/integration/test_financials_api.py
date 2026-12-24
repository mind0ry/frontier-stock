"""재무 데이터 통합 테스트 (실제 PostgreSQL 필요): 수집 작업, 재수집 중복 없음, 시점 필터, 정정 보고서, Market Context 포함."""

from dataclasses import replace
from datetime import date, datetime, timezone
import uuid
from decimal import Decimal

from sqlalchemy import text

from frontier_analytics.config import get_settings
from frontier_analytics.db import session_factory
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
    assert run_once(session_factory(), get_settings()) is True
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
    with session_factory()() as session:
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
    with session_factory()() as s:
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

    with session_factory()() as s:
        changed = replace(latest, report_id="amended", shares_cover_company=False, available_at=now)
        assert store(s, [changed]) == 1
        s.commit()
    partial = client.get(path, params={"as_of": now.isoformat()}).json()["valuation"]
    assert not partial["company_wide"] and partial["market_cap"] == "800"
    assert partial["per"] is None and partial["pbr"] is None


def test_listed_offset_walks_all_domestic_common_stocks(client, migrated_db, monkeypatch):
    from types import SimpleNamespace

    from frontier_analytics.jobs import handlers

    with migrated_db.begin() as conn:
        conn.execute(text("INSERT INTO instruments (instrument_id, exchange, symbol, name, currency, asset_type, is_active, external_ids, source) "
                          "SELECT 'XKRX:' || lpad((n * 10)::text, 6, '0'), 'XKRX', lpad((n * 10)::text, 6, '0'), '종목' || n, 'KRW', 'stock', n <> 3, "
                          "'{}', 'data_go_kr' FROM generate_series(1, 5) n"))
        # 우선주(끝자리 5), 스팩, ETF는 뺀다
        conn.execute(text("INSERT INTO instruments (instrument_id, exchange, symbol, name, currency, asset_type, is_active, external_ids, source) VALUES "
                          "('XKRX:000015', 'XKRX', '000015', '종목1우', 'KRW', 'stock', true, '{}', 'x'), "
                          "('XKOS:400000', 'XKOS', '400000', '어떤스팩1호', 'KRW', 'stock', true, '{}', 'x'), "
                          "('XKRX:069500', 'XKRX', '069500', 'KODEX 200', 'KRW', 'etf', true, '{}', 'x')"))
    seen = []
    monkeypatch.setattr(handlers, "LISTED_BATCH", 3)
    monkeypatch.setattr(handlers, "get_provider", lambda *args, **kwargs: None)
    monkeypatch.setattr(handlers, "ingest_financials", lambda session, provider, targets, years: (
        seen.append(targets), SimpleNamespace(id=uuid.uuid4(), status="succeeded", error=None))[1])
    kind = handlers.JOB_KINDS["ingest_financials"]

    def run(offset):
        with session_factory()() as session:
            return kind.run(session, kind.schema(provider="opendart", include_share_counts=False, listed_offset=offset), get_settings(), uuid.uuid4())

    assert (run(0)["instruments"], run(0)["next_offset"]) == (3, 3)
    last = run(3)
    assert (last["instruments"], last["next_offset"]) == (1, None) and run(6)["instruments"] == 0
    assert seen[0] == ["XKRX:000010", "XKRX:000020", "XKRX:000040"] and seen[2] == ["XKRX:000050"]
    assert client.post("/api/v1/jobs", json={"kind": "ingest_financials", "params": {
        "provider": "opendart", "listed_offset": 0, "instrument_ids": ["XKRX:000010"]}}).status_code == 422
