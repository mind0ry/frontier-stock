"""MockProvider: 외부 호출 없이 결정론적인 모의 응답을 만든다. 개발·테스트 기본 공급자이며 응답에 [모의 응답] 표시를 붙인다."""

import hashlib
import json
import re

from frontier_core.providers.base import AIProviderError, AIRequest, AIResponse

_STANCES = ("근거가 더 필요합니다", "추가 확인 후 판단하겠습니다", "현재로서는 관망(WAIT)이 적절합니다")


def _estimate_tokens(text: str) -> int:
    # 실제 토크나이저 대신 대략적인 추정치 (문자 4개당 1토큰).
    return max(1, len(text) // 4)


def _structured(kind: str, prompt: str, digest: bytes) -> str | None:
    """정해진 형식의 가짜 답변. 내용은 입력의 해시로 정해질 뿐 분석한 것이 아니다."""
    if kind == "decision":
        held = re.search(r" 보유 ([\d,]+)주", prompt)
        choices = ["BUY", "BUY", "WAIT"] + (["SELL", "HOLD"] if held and held.group(1) != "0" else [])
        action = choices[digest[1] % len(choices)]
        order = action in ("BUY", "SELL")
        body = {"action": action, "size_percent": (10 if action == "BUY" else 50) if order else None, "confidence": 0.5,
                "rationale": "[모의 응답] 형식 확인용 판단이다.", "evidence": [{"ref": "R1", "note": "[모의 응답] 계좌 상태"}]}
    elif kind == "retrospective":
        body = {"verdict": "unclear", "why": "[모의 응답] 형식 확인용 복기다.", "missed": [],
                "lesson": {"rule": "[모의 응답] 단기간에 크게 오른 종목은 이후 시장보다 덜 오른다",
                           "applies_when": "최근 수익률이 높을 때"}}
    elif kind == "lesson_check":
        applies = digest[1] % 4 != 0
        body = {"applies": applies, "direction": "down" if applies else None, "reason": "[모의 응답] 형식 확인용"}
    else:
        return None
    return json.dumps(body, ensure_ascii=False)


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
        # 붙은 참고 자료는 답변에 옮기지 않는다
        asked = last_user.partition("\n\n아래 <참고자료>")[0]
        preview = asked[:80] + ("…" if len(asked) > 80 else "")
        content = _structured(request.response_format, last_user, digest) or (
            f"[모의 응답] {request.employee_role} 관점에서 '{preview}'을(를) 검토했습니다. {stance}.")
        prompt_text = "".join(m.content for m in request.messages)
        return AIResponse(
            content=content,
            provider=self.name,
            model=self.model,
            input_tokens=_estimate_tokens(prompt_text),
            output_tokens=_estimate_tokens(content),
            latency_ms=0,
        )
