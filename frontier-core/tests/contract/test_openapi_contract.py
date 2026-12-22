"""API 계약 테스트: core OpenAPI 스냅샷 일치, memory·analytics 계약에 클라이언트 사용 필드 존재, analytics 이벤트 계약과 수신 모델 일치.

API를 의도적으로 바꿨다면 `python -m frontier_core.export_openapi`로 계약 파일을 갱신하고 DECISIONS.md에 기록한다.
"""

import json
import pathlib

import pytest

from frontier_core.main import app

ROOT = pathlib.Path(__file__).resolve().parents[2]
CONTRACT = ROOT / "contracts" / "openapi-v1.json"
# 상위 작업 공간에 있을 때만 확인 (단독 clone이면 건너뜀). 소스 import가 아니라 계약 파일만 읽는다.
MEMORY_CONTRACT = ROOT.parent / "frontier-memory" / "contracts" / "openapi-v1.json"


def test_openapi_matches_contract():
    assert json.loads(CONTRACT.read_text(encoding="utf-8")) == json.loads(json.dumps(app.openapi()))


@pytest.mark.skipif(not MEMORY_CONTRACT.exists(), reason="frontier-memory 계약 파일 없음 (단독 clone)")
def test_memory_client_matches_memory_contract():
    spec = json.loads(MEMORY_CONTRACT.read_text(encoding="utf-8"))
    paths = spec["paths"]
    assert "post" in paths["/api/v1/memories/search"]
    assert "post" in paths["/api/v1/memories/candidates"]
    assert "get" in paths["/api/v1/memories"] and "get" in paths["/api/v1/memories/{memory_id}"]
    assert "post" in paths["/api/v1/memories/{memory_id}/verify"]
    assert "post" in paths["/api/v1/documents/search"] and "post" in paths["/api/v1/graph/mentions"]
    schemas = spec["components"]["schemas"]
    assert {"query", "namespaces", "limit", "as_of"} <= set(schemas["DocumentSearchRequest"]["properties"])
    assert {"document_id", "seq", "title", "source", "observed_at", "content"} <= set(
        schemas["DocumentSearchHit"]["properties"]
    )
    assert {"text", "namespaces", "limit", "as_of"} <= set(schemas["MentionsRequest"]["properties"])
    assert {"nodes", "edges"} <= set(schemas["MentionsOut"]["properties"])
    assert {"id", "src_id", "dst_id", "relation", "status", "source"} <= set(schemas["EdgeOut"]["properties"])
    assert {"query", "namespaces", "limit", "as_of", "modes"} <= set(schemas["SearchRequest"]["properties"])
    assert {"id", "content", "namespace", "source", "observed_at"} <= set(schemas["MemoryOut"]["properties"])
    assert {"memory", "score"} <= set(schemas["SearchHit"]["properties"])
    assert {"namespace", "kind", "content", "mode", "source", "observed_at"} <= set(
        schemas["MemoryCandidateCreate"]["required"]
    )


ANALYTICS_EVENT_SCHEMA = ROOT.parent / "frontier-analytics" / "contracts" / "events" / "market-event-v1.schema.json"


@pytest.mark.skipif(not ANALYTICS_EVENT_SCHEMA.exists(), reason="frontier-analytics 이벤트 계약 없음 (단독 clone)")
def test_event_model_matches_analytics_event_contract():
    from frontier_core.events.schemas import MarketEventIn

    schema = json.loads(ANALYTICS_EVENT_SCHEMA.read_text(encoding="utf-8"))
    model = MarketEventIn.model_json_schema()
    assert set(schema["properties"]) == set(model["properties"])
    assert set(schema["required"]) <= set(model["required"]) | {"payload"}
    assert set(schema["properties"]["type"]["enum"]) == set(model["properties"]["type"]["enum"])


ANALYTICS_CONTRACT = ROOT.parent / "frontier-analytics" / "contracts" / "openapi-v1.json"


@pytest.mark.skipif(not ANALYTICS_CONTRACT.exists(), reason="frontier-analytics 계약 없음 (단독 clone)")
def test_analytics_client_matches_analytics_contract():
    spec = json.loads(ANALYTICS_CONTRACT.read_text(encoding="utf-8"))
    paths = spec["paths"]
    assert "get" in paths["/api/v1/instruments/{instrument_id}/context"]
    assert "post" in paths["/api/v1/paper/orders"]
    context = spec["components"]["schemas"]["MarketContextOut"]["properties"]
    assert {"indicators", "last_trade_date", "staleness_days", "data_source", "synthetic", "currency", "price_adjustments"} <= set(context)
    assert {"ex_date", "ratio"} <= set(spec["components"]["schemas"]["PriceAdjustmentOut"]["properties"])
    market = spec["components"]["schemas"]["MarketContextOut"]
    assert "valuation" in market["properties"] and "valuation" not in market["required"]
    valuation = spec["components"]["schemas"]["ValuationOut"]["properties"]
    assert {"company_wide", "shares_outstanding", "shares_period_end", "shares_source", "shares_available_at",
            "market_cap", "per", "pbr"} <= set(valuation)
    order_schema = spec["components"]["schemas"]["PaperOrderCreate"]
    assert {"account_id", "instrument_id", "side", "quantity", "client_ref"} <= set(order_schema["properties"])
    out = spec["components"]["schemas"]["PaperOrderOut"]["properties"]
    assert {"id", "status", "fill_price", "reject_reason", "price_date"} <= set(out)
