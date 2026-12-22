"""AI 호출 컨텍스트 조합: 역할 시스템 프롬프트 + (선택) 관련 기억 + 최근 대화(L1)를 AIRequest로 만든다. 전체 기록을 무조건 넣지 않는다."""

from collections.abc import Sequence
from dataclasses import dataclass

from frontier_core.agents.prompts import PROMPT_VERSION, system_prompt
from frontier_core.providers.base import AIRequest, ChatMessage

# DB 메시지 역할 → 공급자 메시지 역할
_ROLE_MAP = {"ceo": "user", "employee": "assistant", "system": "system"}


@dataclass(frozen=True)
class HistoryItem:
    role: str  # ceo | employee | system
    content: str


def build_request(
    employee_role: str,
    history: Sequence[HistoryItem],
    recent_limit: int,
    memories: Sequence[str] = (),
    metadata: dict[str, str] | None = None,
) -> AIRequest:
    system = system_prompt(employee_role)
    if memories:
        joined = "\n".join(f"- {m}" for m in memories)
        system += f"\n\n관련 기억(검증된 항목, 출처 확인 필요):\n{joined}"
    messages = [ChatMessage("system", system)]
    messages += [ChatMessage(_ROLE_MAP[h.role], h.content) for h in history[-recent_limit:]]
    return AIRequest(
        employee_role=employee_role,
        messages=tuple(messages),
        prompt_version=PROMPT_VERSION,
        metadata=metadata or {},
    )


def build_task_request(
    employee_role: str, title: str, instruction: str, metadata: dict[str, str] | None = None
) -> AIRequest:
    """업무 실행용 요청: 역할 시스템 프롬프트 + 업무 제목·지시 한 건."""
    history = [HistoryItem("ceo", f"[업무] {title}\n\n{instruction}")]
    return build_request(employee_role, history, recent_limit=1, metadata=metadata)
