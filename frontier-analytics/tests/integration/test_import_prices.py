"""CSV 시세의 출처 격리·분할 조정·멱등 적재와 재생 계좌 체결까지 PostgreSQL로 검증한다."""

from decimal import Decimal

import pytest
from sqlalchemy import select

from frontier_analytics.config import get_settings
from frontier_analytics.db import _session_factory
from frontier_analytics.events.models import MarketEvent
from frontier_analytics.import_prices import import_prices
from frontier_analytics.job_worker import run_once
from frontier_analytics.storage.adjustments import load

CSV = b"""instrument_id,trade_date,open,high,low,close,volume,split_adjusted_close,available_at
XKRX:005930,2025-01-02,10000,10100,9900,10000,100000,5000,
XKRX:005930,2025-01-03,5000,5100,4900,5000,100000,5000,2025-01-03T16:00:00+09:00
XKRX:005930,2025-01-06,5100,5200,5000,5150,100000,5150,2025-01-06T16:00:00+09:00
XKRX:005930,2025-01-07,5150,5250,5100,5200,100000,5200,2025-01-07T16:00:00+09:00
"""
BARS = "/api/v1/instruments/XKRX:005930/bars/daily"


def test_import_is_idempotent_and_runs_a_non_fixture_replay(client):
    client.post("/api/v1/ingestion/instruments", json={"provider": "fixture"})
    sessions = _session_factory()
    with sessions() as session:
        run, source, created = import_prices(session, CSV, "sample", "테스트 원본")
        repeated, _, duplicate = import_prices(session, CSV, "sample", "테스트 원본")
        assert created and not duplicate and repeated.id == run.id and run.rows_stored == 4
        assert run.params["source_ref"] == "테스트 원본"
        assert [item.ratio for item in load(session, "XKRX:005930", source)] == [Decimal("0.5")]
        assert session.scalar(select(MarketEvent.event_id)) is None
    bars = client.get(BARS, params={"source": source}).json()["bars"]
    assert len(bars) == 4
    assert client.get(BARS).json()["bars"] == []
    assert client.get("/api/v1/instruments/XKRX:005930/context").json()["bars_used"] == 0
    normal = client.post("/api/v1/paper/accounts", json={
        "name": "일반 계좌", "currency": "KRW", "initial_cash": "10000000", "data_source": source})
    assert normal.status_code == 400
    assert client.get(BARS, params={"source": source, "as_of": "2025-01-02T14:59:59Z"}).json()["bars"] == []

    created = client.post("/api/v1/replay/strategy-comparisons", json={
        "currency": "KRW", "start": "2025-01-02", "end": "2025-01-07", "data_source": source,
        "initial_cash": "10000000", "instrument_ids": ["XKRX:005930"],
        "strategies": [{"name": "기준", "strategy": "buy_and_hold"}, {"name": "모멘텀", "strategy": "momentum"}],
    })
    assert created.status_code == 202 and run_once(sessions, get_settings())
    result = client.get(f"/api/v1/jobs/{created.json()['id']}").json()
    assert result["status"] == "succeeded" and result["result"]["synthetic"] is False
    account = result["result"]["cases"][0]["account_id"]
    orders = client.get(f"/api/v1/paper/accounts/{account}/orders").json()
    assert any(row["status"] in ("filled", "partially_filled") and row["price_source"] == source for row in orders)


def test_import_rejects_prices_reported_before_market_close(client):
    client.post("/api/v1/ingestion/instruments", json={"provider": "fixture"})
    with _session_factory()() as session, pytest.raises(ValueError, match="마감 이후"):
        import_prices(session, CSV.replace(b"16:00:00", b"10:00:00"), "sample", "테스트 원본")
    assert client.get(BARS).json()["bars"] == []
