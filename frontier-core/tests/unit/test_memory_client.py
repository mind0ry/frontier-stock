"""memory 클라이언트 단위 테스트 (httpx.MockTransport): 검색 응답 파싱, 연결 오류 재시도, 오류 응답 처리, 장애 시 대화 컨텍스트 폴백, 인증 헤더."""

import asyncio

import httpx
import pytest

from frontier_core.clients.memory import MemoryClient, MemoryClientError
from frontier_core.context.memory_context import fetch_memory_context

HIT = {
    "memory": {
        "id": "11111111-1111-1111-1111-111111111111",
        "content": "HBM 공급 부족",
        "namespace": "shared",
        "source": "dart",
        "observed_at": "2026-12-01T00:00:00Z",
    },
    "score": 0.03,
    "keyword_rank": 1,
    "vector_rank": None,
}


def _client(handler) -> MemoryClient:
    return MemoryClient("http://memory", transport=httpx.MockTransport(handler))


def test_search_parses_hits_and_sends_namespaces():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["body"] = request.read().decode()
        seen["rid"] = request.headers.get("x-request-id")
        return httpx.Response(200, json={"hits": [HIT], "embedding_model": "hash-dev-v1"})

    hits = asyncio.run(_client(handler).search("HBM", ["employee:cio", "shared"], request_id="rid-1"))
    assert hits[0].content == "HBM 공급 부족" and hits[0].source == "dart"
    assert '"employee:cio"' in seen["body"] and seen["rid"] == "rid-1"


def test_retries_connection_errors_then_succeeds():
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] < 3:
            raise httpx.ConnectError("down", request=request)
        return httpx.Response(200, json={"hits": [], "embedding_model": None})

    assert asyncio.run(_client(handler).search("q", ["shared"])) == []
    assert calls["n"] == 3


def test_error_status_raises_without_retry():
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        return httpx.Response(500, text="boom")

    with pytest.raises(MemoryClientError):
        asyncio.run(_client(handler).search("q", ["shared"]))
    assert calls["n"] == 1


def test_memory_context_falls_back_when_unavailable():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, text="unavailable")

    lines, info = asyncio.run(fetch_memory_context(_client(handler), "cio", "질문", limit=3))
    assert lines == [] and info == {"memory_status": "unavailable"}


def test_memory_context_disabled():
    lines, info = asyncio.run(fetch_memory_context(None, "cio", "질문", limit=3))
    assert lines == [] and info == {"memory_status": "disabled"}


def test_client_sends_bearer_token_and_caller():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["auth"] = request.headers.get("authorization")
        seen["caller"] = request.headers.get("x-caller-service")
        return httpx.Response(200, json={"hits": [], "embedding_model": None})

    client = MemoryClient("http://memory", transport=httpx.MockTransport(handler), token="tok")
    asyncio.run(client.search("q", ["shared"]))
    assert seen == {"auth": "Bearer tok", "caller": "core"}
