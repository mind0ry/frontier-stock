"""MockProvider와 컨텍스트 조합 단위 테스트: 결정론적 응답, 장애 재현, 시스템 프롬프트·최근 메시지 제한·기억 삽입."""

import asyncio

import pytest

from frontier_core.agents.prompts import PROMPT_VERSION
from frontier_core.context.builder import HistoryItem, build_request
from frontier_core.providers.base import AIProviderError
from frontier_core.providers.mock import MockProvider


def test_build_request_limits_history_and_maps_roles():
    history = [HistoryItem("ceo", f"질문 {i}") if i % 2 == 0 else HistoryItem("employee", f"답 {i}") for i in range(10)]
    request = build_request("risk_manager", history, recent_limit=3)
    assert request.prompt_version == PROMPT_VERSION
    assert request.messages[0].role == "system"
    assert "리스크 관리자" in request.messages[0].content
    assert [m.content for m in request.messages[1:]] == ["답 7", "질문 8", "답 9"]
    assert [m.role for m in request.messages[1:]] == ["assistant", "user", "assistant"]


def test_build_request_includes_memories():
    request = build_request("cio", [HistoryItem("ceo", "질문")], recent_limit=5, memories=["기억 A"])
    assert "기억 A" in request.messages[0].content


def test_mock_provider_is_deterministic_and_marked():
    request = build_request("cio", [HistoryItem("ceo", "삼성전자 어때?")], recent_limit=5)
    a = asyncio.run(MockProvider().generate(request))
    b = asyncio.run(MockProvider().generate(request))
    assert a == b
    assert a.content.startswith("[모의 응답]")
    assert a.provider == "mock" and a.output_tokens > 0


def test_mock_provider_failure():
    request = build_request("cio", [HistoryItem("ceo", "질문")], recent_limit=5)
    with pytest.raises(AIProviderError):
        asyncio.run(MockProvider(fail=True).generate(request))
