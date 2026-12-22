"""투자 판단 스키마 규칙과 analytics 클라이언트 단위 테스트: 주문 행동 필수값, paper 전용, Market Context·모의 주문 요청 형식(MockTransport)."""

import asyncio
import json
import uuid

import httpx
import pytest
from pydantic import ValidationError

from frontier_core.clients.analytics import AnalyticsClient, AnalyticsClientError
from frontier_core.decisions.schemas import DecisionCreate

ACCOUNT = str(uuid.uuid4())
EVIDENCE = [{"type": "context", "value": "close_vs_sma_20=0.05"}]


def _decision(**overrides):
    values = dict(
        employee_id="cio", instrument_id="XKRX:005930", action="BUY", quantity=10, rationale="근거",
        evidence=EVIDENCE, paper_account_id=ACCOUNT,
    )
    values.update(overrides)
    return DecisionCreate(**values)


def test_order_actions_require_quantity_account_evidence():
    _decision()
    for missing in ("quantity", "paper_account_id"):
        with pytest.raises(ValidationError):
            _decision(**{missing: None})
    with pytest.raises(ValidationError):
        _decision(evidence=[])


def test_hold_and_wait_have_no_quantity():
    assert _decision(action="WAIT", quantity=None, paper_account_id=None, evidence=[]).action == "WAIT"
    with pytest.raises(ValidationError):
        _decision(action="HOLD", quantity=5)


def test_only_paper_mode():
    with pytest.raises(ValidationError):
        _decision(mode="live")


def _client(handler):
    return AnalyticsClient("http://analytics", transport=httpx.MockTransport(handler))


def test_market_context_request():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        return httpx.Response(200, json={"instrument_id": "XKRX:005930", "indicators": {}})

    data = asyncio.run(_client(handler).market_context("XKRX:005930", include_synthetic=True))
    assert data["instrument_id"] == "XKRX:005930"
    assert "/api/v1/instruments/XKRX:005930/context" in seen["url"] and "include_synthetic=true" in seen["url"]


def test_paper_order_sends_idempotency_key():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["key"] = request.headers.get("idempotency-key")
        seen["body"] = json.loads(request.read())
        return httpx.Response(201, json={"id": "o1", "status": "filled"})

    order = asyncio.run(_client(handler).place_paper_order(ACCOUNT, "XKRX:005930", "buy", 3, "decision:abc"))
    assert order["status"] == "filled" and seen["key"] == "decision:abc"
    assert seen["body"]["side"] == "buy" and seen["body"]["quantity"] == 3


def test_error_status_carries_code():
    with pytest.raises(AnalyticsClientError) as info:
        asyncio.run(_client(lambda r: httpx.Response(404, text="nope")).market_context("X"))
    assert info.value.status_code == 404
