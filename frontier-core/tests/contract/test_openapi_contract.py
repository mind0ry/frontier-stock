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
    assert {"query", "namespaces", "limit", "as_of", "point_in_time", "modes"} <= set(schemas["SearchRequest"]["properties"])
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


EXECUTION = ROOT.parent / "frontier-execution" / "contracts"


@pytest.mark.skipif(not EXECUTION.exists(), reason="frontier-execution 계약 없음 (단독 clone)")
def test_execution_client_and_events_match_execution_contract():
    from frontier_core.events.schemas import ExecutionEventIn

    spec = json.loads((EXECUTION / "openapi-v1.json").read_text(encoding="utf-8"))
    schemas = spec["components"]["schemas"]
    assert "get" in spec["paths"]["/api/v1/accounts/{account_id}"] and "get" in spec["paths"]["/api/v1/risk-policies/active"]
    assert "post" in spec["paths"]["/api/v1/order-intents"]
    assert {"currency", "mode"} <= set(schemas["AccountDetail"]["required"]) and "version" in schemas["PolicyOut"]["required"]
    assert "get" in spec["paths"]["/api/v1/accounts"] and "get" in spec["paths"]["/api/v1/kill-switch"]
    # CEO 화면이 쓰는 항목
    assert {"id", "name", "mode", "currency", "cash", "initial_cash", "allow_synthetic", "blocked_reason", "reconciled_at"} <= set(
        schemas["AccountDetail"]["required"])
    assert {"engaged", "actor", "reason", "updated_at"} <= set(schemas["KillSwitchOut"]["required"])
    sent = {"account_id", "instrument_id", "side", "quantity", "policy_version", "strategy_version", "client_ref"}
    assert sent <= set(schemas["IntentCreate"]["properties"]) and set(schemas["IntentCreate"]["required"]) <= sent
    assert {"id", "status", "filled_quantity", "avg_fill_price", "error", "violations"} <= set(schemas["IntentOut"]["required"])
    event = json.loads((EXECUTION / "events" / "execution-event-v1.schema.json").read_text(encoding="utf-8"))
    model = ExecutionEventIn.model_json_schema()
    assert set(event["properties"]) == set(model["properties"]) and set(event["required"]) == set(model["required"])
    assert event["properties"]["type"]["enum"] == model["properties"]["type"]["enum"]


ANALYTICS_CONTRACT = ROOT.parent / "frontier-analytics" / "contracts" / "openapi-v1.json"


@pytest.mark.skipif(not ANALYTICS_CONTRACT.exists(), reason="frontier-analytics 계약 없음 (단독 clone)")
def test_analytics_client_matches_analytics_contract():
    spec = json.loads(ANALYTICS_CONTRACT.read_text(encoding="utf-8"))
    paths = spec["paths"]
    assert "get" in paths["/api/v1/instruments/{instrument_id}/context"]
    assert "post" in paths["/api/v1/paper/orders"]
    assert {"id", "status", "filled_quantity", "fill_price", "reject_reason", "price_date", "reference_price", "reference_date"} <= set(
        spec["components"]["schemas"]["PaperOrderOut"]["required"])
    assert "next_open" in spec["components"]["schemas"]["PaperOrderCreate"]["properties"]["fill_timing"]["enum"]
    assert "as_of" in spec["components"]["schemas"]["PaperOrderCreate"]["properties"]
    comparison = paths["/api/v1/paper/comparison"]["get"]["parameters"]
    assert {"currency", "account_id", "replay", "include_synthetic"} <= {p["name"] for p in comparison}
    assert {"start", "end", "accounts"} <= set(spec["components"]["schemas"]["ComparisonOut"]["required"])
    schemas = spec["components"]["schemas"]
    # AI 판단 업무가 쓰는 계좌·대기 주문·뉴스 항목
    assert "get" in paths["/api/v1/paper/accounts/{account_id}"] and "post" in paths["/api/v1/paper/accounts/{account_id}/advance"]
    advanced = paths["/api/v1/paper/accounts/{account_id}/advance"]["post"]["responses"]["200"]["content"]["application/json"]["schema"]
    assert advanced["$ref"].endswith("/PaperAccountOut")
    assert {"currency", "cash", "equity", "positions", "strategy", "replay_clock"} <= set(schemas["PaperAccountOut"]["properties"])
    assert {"instrument_id", "quantity", "avg_price"} <= set(schemas["PaperPositionOut"]["required"])
    assert {"side", "quantity", "reference_price", "status", "instrument_id"} <= set(schemas["PaperOrderOut"]["required"])
    assert {"kind", "title", "available_at", "publisher", "source", "synthetic"} <= set(schemas["NewsItemOut"]["required"])
    # 재생 비교가 쓰는 준비 요청·규칙 신호·출처 고정 조회
    from frontier_core.replay.schemas import ReplayComparisonCreate

    prepare = schemas["ReplayDecisionComparisonRequest"]
    sent = set(ReplayComparisonCreate.model_fields) - {"employee_id"} | {"comparison_id"}
    assert sent == set(prepare["properties"]) and set(prepare["required"]) <= sent
    assert "post" in paths["/api/v1/replay/decision-comparisons"]
    assert {"accounts", "events", "warnings", "start_at", "end_at"} <= set(schemas["ReplayDecisionComparisonOut"]["required"])
    assert {"index", "quant", "ai", "quant_ai"} == set(schemas["ReplayDecisionAccounts"]["required"])
    assert "get" in paths["/api/v1/paper/accounts/{account_id}/signals/{instrument_id}"]
    assert {"instrument_id", "strategy", "signal", "instruments", "as_of_trade_date", "data_source"} <= set(
        schemas["StrategySignalOut"]["required"])
    assert "data_source" in {p["name"] for p in paths["/api/v1/instruments/{instrument_id}/context"]["get"]["parameters"]}
    assert {"instrument_id", "as_of", "include_synthetic", "limit"} <= {p["name"] for p in paths["/api/v1/news"]["get"]["parameters"]}
    assert "get" in paths["/api/v1/market-calendar/{calendar}/{day}"]
    assert "is_session" in spec["components"]["schemas"]["CalendarDayOut"]["required"]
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


ANALYTICS_CONTRACT = ROOT.parent / "frontier-analytics" / "contracts" / "openapi-v1.json"


@pytest.mark.skipif(not ANALYTICS_CONTRACT.exists(), reason="frontier-analytics 계약 없음 (단독 clone)")
def test_regime_and_screener_match_analytics_contract():
    spec = json.loads(ANALYTICS_CONTRACT.read_text(encoding="utf-8"))
    schemas = spec["components"]["schemas"]
    params = {p["name"] for p in spec["paths"]["/api/v1/screener"]["get"]["parameters"]}
    assert {"currency", "limit", "as_of", "include_synthetic"} <= params
    assert "get" in spec["paths"]["/api/v1/market-regime"]
    assert {"currency", "instrument_id", "last_trade_date", "data_source", "synthetic", "state", "trend", "high_volatility",
            "close_vs_sma_60", "volatility_20d_annualized"} <= set(schemas["MarketRegimeOut"]["required"])
    assert {"evaluated", "matched", "items"} <= set(schemas["ScreenerOut"]["required"])
    assert {"instrument_id", "name", "last_trade_date", "close", "avg_value_20", "volume_ratio", "return_20d", "return_60d",
            "data_source", "synthetic"} <= set(schemas["ScreenerItemOut"]["required"])
