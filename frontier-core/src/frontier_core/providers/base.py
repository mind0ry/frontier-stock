"""AIProvider 인터페이스와 요청/응답 자료형. 실제 공급자(Anthropic/OpenAI API, CLI 등)는 이 인터페이스를 구현한다."""

from dataclasses import dataclass, field
from typing import Literal, Protocol

ChatRole = Literal["system", "user", "assistant"]
# text가 아니면 정해진 JSON 형식으로 답해야 하는 업무다. 실제 공급자는 지원하는 경우 구조화 출력 기능을 쓴다
ResponseFormat = Literal["text", "decision", "retrospective", "lesson_check"]


@dataclass(frozen=True)
class ChatMessage:
    role: ChatRole
    content: str


@dataclass(frozen=True)
class AIRequest:
    employee_role: str
    messages: tuple[ChatMessage, ...]
    prompt_version: str
    max_output_tokens: int = 1024
    response_format: ResponseFormat = "text"
    # 추적용 메타데이터 (trace_id, conversation_id 등). 공급자에 그대로 전달하지 않는다.
    metadata: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class AIResponse:
    content: str
    provider: str
    model: str
    input_tokens: int
    output_tokens: int
    latency_ms: int


class AIProviderError(Exception):
    """공급자 호출 실패 (한도 소진, 타임아웃, 인증 실패 등)."""


class AIProvider(Protocol):
    name: str
    model: str

    async def generate(self, request: AIRequest) -> AIResponse: ...
