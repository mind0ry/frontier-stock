"""업무 실행기: 임대한 업무 하나를 담당 직원 역할로 AI 공급자에 보내고 결과를 저장한다(성공 시 학습 후보 outbox 기록). 타임아웃·공급자 오류는 재시도 규칙으로 넘긴다."""

import asyncio
import logging
from datetime import datetime, timezone

from sqlalchemy.ext.asyncio import AsyncSession

from frontier_core.academy import learning as learning_mod
from frontier_core.clients.analytics import AnalyticsClient
from frontier_core.clients.memory import MemoryClient
from frontier_core.context.builder import build_task_request
from frontier_core.context.market_context import MACRO_ROLES, fetch_macro_lines, fetch_market_lines
from frontier_core.context.memory_context import fetch_memory_context
from frontier_core.context.reference_context import fetch_reference_context
from frontier_core.employees.models import Employee
from frontier_core.providers.base import AIProvider, AIProviderError
from frontier_core.tasks import service
from frontier_core.tasks.models import Task

logger = logging.getLogger(__name__)


async def execute_task(
    session: AsyncSession,
    provider: AIProvider,
    task: Task,
    learning: bool = False,
    memory_client: MemoryClient | None = None,
    memory_limit: int = 5,
    document_limit: int = 0,
    relation_limit: int = 0,
    analytics_client: AnalyticsClient | None = None,
    market_limit: int = 0,
    include_synthetic: bool = False,
) -> Task | None:
    """learning=True면 성공 결과를 memory 기억 후보로 outbox에 함께 기록한다.
    memory_client가 있으면 관련 기억(replay면 as_of까지)을 프롬프트에 넣는다. 기억 서비스 장애는 무시하고 진행한다.
    document_limit·relation_limit이 0보다 크면 관련 문서와 지식 그래프 관계를 참고 자료로 붙인다.
    analytics_client가 있으면 업무에 적힌 종목의 시세·재무를 최대 market_limit개까지, 시장 담당 직원에게는 경제지표도 붙인다."""
    employee = await session.get(Employee, task.employee_id)
    if employee is None or not employee.is_active:
        # 재시도해도 소용없으므로 바로 실패 처리
        return await service.fail_or_retry(session, task, f"employee {task.employee_id} unavailable", final=True)

    as_of = task.as_of.isoformat() if task.as_of else None
    memories, context_info = [], {"memory_status": "disabled"}
    if memory_client is not None and memory_limit > 0:
        memories, context_info = await fetch_memory_context(
            memory_client, task.employee_id, f"{task.title} {task.instruction}"[:1000], memory_limit,
            request_id=task.trace_id, as_of=as_of,
        )
    references: list[str] = []
    if analytics_client is not None and market_limit > 0:
        references, market_info = await fetch_market_lines(
            analytics_client, f"{task.title} {task.instruction}", market_limit, include_synthetic,
            request_id=task.trace_id, as_of=as_of,
        )
        context_info = {**context_info, **market_info}
        # analytics가 응답하지 않으면 다시 묻지 않는다
        if employee.role in MACRO_ROLES and market_info["market_status"] == "ok":
            macro_lines, macro_info = await fetch_macro_lines(analytics_client, include_synthetic, task.trace_id, as_of)
            references += macro_lines
            context_info = {**context_info, **macro_info}
    # 기억 조회가 이미 실패했으면 같은 서비스에 다시 묻지 않는다.
    if memory_client is not None and (document_limit > 0 or relation_limit > 0) and (
        context_info["memory_status"] != "unavailable"
    ):
        found, reference_info = await fetch_reference_context(
            memory_client, task.employee_id, f"{task.title} {task.instruction}", document_limit, relation_limit,
            request_id=task.trace_id, as_of=as_of,
        )
        references += found
        context_info = {**context_info, **reference_info}
    request = build_task_request(
        employee.role, task.title, task.instruction, metadata={"task_id": str(task.id)},
        memories=memories, as_of=as_of, references=references,
    )
    try:
        response = await asyncio.wait_for(provider.generate(request), timeout=task.timeout_seconds)
    except TimeoutError:
        logger.warning("task %s timed out", task.id)
        return await service.fail_or_retry(session, task, f"timeout after {task.timeout_seconds}s")
    except AIProviderError as exc:
        logger.warning("task %s provider error: %s", task.id, exc)
        return await service.fail_or_retry(session, task, f"provider error: {exc}")

    meta = {
        "provider": response.provider,
        "model": response.model,
        "prompt_version": request.prompt_version,
        "input_tokens": response.input_tokens,
        "output_tokens": response.output_tokens,
        "latency_ms": response.latency_ms,
        "run_mode": task.run_mode,
        **context_info,
    }

    def record_learning(done: Task) -> None:
        finished = datetime.now(timezone.utc)
        payload = learning_mod.task_result_candidate(done, response.content, response.provider, finished)
        learning_mod.enqueue(session, done, payload)

    return await service.complete_task(
        session,
        task,
        response.content,
        meta,
        response.input_tokens + response.output_tokens,
        on_success=record_learning if learning else None,
    )
