"""MockProvider: 외부 호출 없이 결정론적인 모의 응답을 만든다. 개발·테스트 기본 공급자이며 응답에 [모의 응답] 표시를 붙인다."""

import hashlib

from frontier_core.providers.base import AIProviderError, AIRequest, AIResponse

_STANCES = ("근거가 더 필요합니다", "추가 확인 후 판단하겠습니다", "현재로서는 관망(WAIT)이 적절합니다")


def _estimate_tokens(text: str) -> int:
    # 실제 토크나이저 대신 대략적인 추정치 (문자 4개당 1토큰).
    return max(1, len(text) // 4)


class MockProvider:
    name = "mock"
    model = "mock-v1"

    def __init__(self, fail: bool = False):
        # fail=True면 공급자 장애 상황을 재현한다 (테스트용).
        self.fail = fail

    async def generate(self, request: AIRequest) -> AIResponse:
        if self.fail:
            raise AIProviderError("mock provider configured to fail")
        last_user = next((m.content for m in reversed(request.messages) if m.role == "user"), "")
        digest = hashlib.sha256(f"{request.employee_role}:{last_user}".encode()).digest()
        stance = _STANCES[digest[0] % len(_STANCES)]
        preview = last_user[:80] + ("…" if len(last_user) > 80 else "")
        content = f"[모의 응답] {request.employee_role} 관점에서 '{preview}'을(를) 검토했습니다. {stance}."
        prompt_text = "".join(m.content for m in request.messages)
        return AIResponse(
            content=content,
            provider=self.name,
            model=self.model,
            input_tokens=_estimate_tokens(prompt_text),
            output_tokens=_estimate_tokens(content),
            latency_ms=0,
        )
