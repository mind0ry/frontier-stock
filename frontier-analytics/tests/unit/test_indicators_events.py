"""지표·이벤트 감지·이벤트 계약 단위 테스트: 수익률/이동평균/이전 평균, 가격 급변·거래량 급증, outbox 재시도 대기, market-event v1 계약 키 일치."""

import json
import pathlib
import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from frontier_analytics.events.detector import BarPoint, Thresholds, detect
from frontier_analytics.events.models import MarketEvent
from frontier_analytics.events.publisher import BACKOFF_MAX_SECONDS, backoff
from frontier_analytics.events.service import to_contract
from frontier_analytics.indicators.daily import pct_change, prior_mean, sma

D = Decimal
SCHEMA = pathlib.Path(__file__).resolve().parents[2] / "contracts" / "events" / "market-event-v1.schema.json"


def test_indicators():
    assert pct_change([D(100), D(110), D(99)]) == [None, D("0.1"), D("-0.1")]
    assert sma([D(1), D(2), D(3), D(4)], 2) == [None, D("1.5"), D("2.5"), D("3.5")]
    assert prior_mean([10, 20, 30, 40], 2) == [None, None, D(15), D(25)]


def _points(closes, volumes):
    t0 = datetime(2026, 1, 1, 7, tzinfo=timezone.utc)
    return [
        BarPoint("XKRX:005930", date(2026, 1, 1) + timedelta(days=i), D(c), v, t0 + timedelta(days=i), "test")
        for i, (c, v) in enumerate(zip(closes, volumes))
    ]


def test_detect_price_jump_and_volume_spike():
    closes = [100] * 21 + [110]
    volumes = [1000] * 21 + [5000]
    events = detect(_points(closes, volumes), Thresholds(volume_window=20))
    assert {e.type for e in events} == {"price_jump", "volume_spike"}
    jump = next(e for e in events if e.type == "price_jump")
    assert jump.payload["return"] == "0.1" and jump.trade_date == date(2026, 1, 22)
    spike = next(e for e in events if e.type == "volume_spike")
    assert spike.payload["multiple"] == "5"


def test_no_events_below_threshold_or_without_history():
    assert detect(_points([100, 105, 100], [1000, 9000, 1000]), Thresholds(volume_window=20)) == []


def test_backoff():
    assert backoff(1) == timedelta(seconds=5)
    assert backoff(100) == timedelta(seconds=BACKOFF_MAX_SECONDS)


def test_contract_payload_matches_schema():
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    now = datetime(2026, 1, 1, tzinfo=timezone.utc)
    event = MarketEvent(
        event_id=uuid.uuid4(), type="price_jump", instrument_id="XKRX:005930", trade_date=date(2026, 1, 1),
        occurred_at=now, available_at=now, data_source="test", synthetic=False, payload={"return": "0.1"},
        trace_id=None,
    )
    body = to_contract(event)
    assert set(body) == set(schema["properties"])
    assert set(schema["required"]) <= set(body)
    assert body["type"] in schema["properties"]["type"]["enum"]
    assert body["schema_version"] == schema["properties"]["schema_version"]["const"]
