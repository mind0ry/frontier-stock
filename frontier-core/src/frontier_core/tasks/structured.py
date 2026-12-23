"""정해진 JSON 형식으로 답해야 하는 업무(판단·복기·교훈 재확인)의 공통 틀.

업무 종류마다 준비 함수가 Prepared를 돌려준다. 실행기는 AI 답변을 parse로 검증하고, 통과하면 save를 업무 완료와 같은 트랜잭션에서 부른다.
형식이 틀리면 이유를 알려 주고 다시 시킨다. 받지 못한 답변은 어떤 기록도 바꾸지 않는다.
"""

import json
import re
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from typing import Any, TypeVar

from pydantic import BaseModel, ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from frontier_core.providers.base import ResponseFormat
from frontier_core.tasks.models import Task

M = TypeVar("M", bound=BaseModel)
_FENCE = re.compile(r"^\s*```(?:json)?\s*\n(.*?)\n\s*```\s*$", re.DOTALL)


class InvalidAnswer(Exception):
    """AI 답변을 받아들일 수 없다. final이면 다시 시켜도 달라지지 않는다."""

    def __init__(self, message: str, final: bool = False):
        super().__init__(message)
        self.final = final


@dataclass(frozen=True)
class Prepared:
    response_format: ResponseFormat
    # 답변 형식 설명 (업무 지시 뒤에 붙인다)
    format_guide: str
    # (답변, 번호 → 참고 자료) → 검증된 값. 받아들일 수 없으면 InvalidAnswer
    parse: Callable[[str, dict[str, str]], Any]
    save: Callable[[AsyncSession, Task, Any, dict[str, Any]], Awaitable[None]]
    references: Sequence[str] = field(default_factory=list)
    # 직원의 기억과 시장 자료도 붙일지. 복기와 재확인은 필요한 자료만 주고 나머지는 섞지 않는다
    gather_context: bool = False
    # 저장이 끝난 뒤 이어서 할 일 (실패해도 업무 결과는 유지된다)
    after_commit: Callable[[AsyncSession, Task], Awaitable[None]] | None = None


def number_items(items: Sequence[str], prefix: str) -> dict[str, str]:
    """참고 자료에 번호를 붙인다. AI는 이 번호로만 근거를 댈 수 있다."""
    return {f"{prefix}{i}": item for i, item in enumerate(items, 1)}


def parse_json(content: str, model: type[M]) -> M:
    """답변 전체가 JSON 객체 하나(또는 그것만 담은 코드 블록)여야 한다."""
    if match := _FENCE.match(content):
        content = match.group(1)
    try:
        data = json.loads(content)
    except ValueError as exc:
        raise InvalidAnswer("answer is not a single JSON object") from exc
    try:
        return model.model_validate(data)
    except ValidationError as exc:
        problems = "; ".join(f"{'.'.join(map(str, e['loc'])) or 'answer'}: {e['msg']}" for e in exc.errors()[:5])
        raise InvalidAnswer(problems[:500]) from exc
