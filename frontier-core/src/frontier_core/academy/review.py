"""학습 루프 2단계: 기억 후보 검증. 후보마다 리스크 관리자 검증 업무를 만들고, CEO 또는 memory:verify 권한 직원이 승인·거절한다.

규칙 (MASTER_PROMPT §9): AI가 작성한 교훈은 후보로 두고 독립 검증 후에만 승격한다. dev 모드(MockProvider 등) 후보는 승격하지 않는다.
승인에는 근거가 1건 이상 필요하다. 실제 상태 변경 이력은 memory의 memory_status_changes에 남는다.
"""

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from frontier_core.clients.memory import MemoryClient, MemoryClientError
from frontier_core.employees.service import get_active_employee, has_permission
from frontier_core.errors import Conflict, DomainError, NotFound, UpstreamError
from frontier_core.tasks.schemas import TaskCreate

REVIEWER_ID = "risk-manager"
VERIFY_PERMISSION = "memory:verify"
CEO_ACTOR = "ceo"


class Forbidden(DomainError):
    status_code = 403
    code = "forbidden"


def review_task_for(memory_id: str, payload: dict[str, Any]) -> TaskCreate:
    """기억 후보 검증 업무 (리스크 관리자). 같은 후보로 두 번 만들지 않도록 dedupe_key를 쓴다."""
    return TaskCreate(
        employee_id=REVIEWER_ID,
        kind="review",
        title=f"[기억 후보 검증] {payload.get('namespace')} {memory_id[:8]}",
        instruction=(
            "다음 기억 후보가 사실·근거에 기반하는지 독립적으로 검토하라. 확인 가능한 근거(공시·데이터·출처)를 나열하고, "
            "승인 또는 거절 권고와 이유를 제시하라. 근거가 부족하면 거절을 권고한다.\n"
            f"memory_id: {memory_id}\n출처: {payload.get('source')} / {payload.get('source_ref')}\n"
            f"관측 시각: {payload.get('observed_at')}\n내용:\n{payload.get('content', '')[:4000]}"
        ),
        priority=4,
        dedupe_key=f"memory-review:{memory_id}",
    )


async def check_actor(session: AsyncSession, actor: str) -> str:
    """승인·거절 주체 확인. 반환: memory에 기록할 actor 문자열."""
    if actor == CEO_ACTOR:
        return "core:ceo"
    employee = await get_active_employee(session, actor)
    if not has_permission(employee, VERIFY_PERMISSION):
        raise Forbidden(f"{actor} lacks {VERIFY_PERMISSION}")
    return f"core:{employee.id}"


def _map_error(exc: MemoryClientError) -> DomainError:
    if exc.status_code == 404:
        return NotFound("memory not found")
    if exc.status_code in (409, 422):
        return Conflict(f"memory rejected the change: {exc}")
    return UpstreamError(f"memory unavailable: {exc}")


async def decide(
    session: AsyncSession,
    client: MemoryClient,
    memory_id: str,
    approve: bool,
    actor: str,
    reason: str,
    evidence: list[dict[str, Any]],
    request_id: str | None = None,
) -> dict[str, Any]:
    recorded_actor = await check_actor(session, actor)
    try:
        memory = await client.get_memory(memory_id, request_id)
    except MemoryClientError as exc:
        raise _map_error(exc) from exc
    if memory["status"] != "candidate":
        raise Conflict(f"memory is {memory['status']}, only candidate can be decided")
    if approve and memory["mode"] == "dev":
        raise Conflict("dev mode memories are never promoted to verified")
    if approve and not evidence:
        raise DomainError("approval requires at least one evidence item")
    try:
        return await client.change_status(
            memory_id, "verified" if approve else "rejected", recorded_actor, reason, evidence, request_id
        )
    except MemoryClientError as exc:
        raise _map_error(exc) from exc
