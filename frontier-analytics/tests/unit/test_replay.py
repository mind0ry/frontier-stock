"""replay 단위 테스트: 재생 이벤트 본문(새 event_id 결정성, mode·replay_run_id·as_of), 계약 스키마 필드 일치."""

import json
import pathlib
import uuid
from datetime import date, datetime, timezone

from frontier_analytics.events.models import MarketEvent
from frontier_analytics.replay.service import replay_payload

SCHEMA = pathlib.Path(__file__).resolve().parents[2] / "contracts" / "events" / "market-event-v1.schema.json"


def _event():
    t = datetime(2025, 3, 3, 7, tzinfo=timezone.utc)
    return MarketEvent(event_id=uuid.uuid4(), type="price_jump", instrument_id="XKRX:005930",
                       trade_date=date(2025, 3, 3), occurred_at=t, available_at=t, data_source="test",
                       synthetic=False, payload={"return": "0.1"}, trace_id=None)


def test_replay_payload_fields_and_deterministic_id():
    event, run_id = _event(), uuid.uuid4()
    a, b = replay_payload(event, run_id), replay_payload(event, run_id)
    assert a["event_id"] == b["event_id"] != str(event.event_id)
    assert replay_payload(event, uuid.uuid4())["event_id"] != a["event_id"]
    assert a["mode"] == "replay" and a["replay_run_id"] == str(run_id)
    assert a["as_of"] == event.available_at.isoformat()


def test_replay_payload_matches_schema():
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    body = replay_payload(_event(), uuid.uuid4())
    assert set(body) == set(schema["properties"])
    assert body["mode"] in schema["properties"]["mode"]["enum"]
