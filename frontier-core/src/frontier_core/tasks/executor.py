"""업무 실행기: 임대한 업무 하나를 담당 직원 역할로 AI 공급자에 보내고 결과를 저장한다. 타임아웃·공급자 오류는 재시도 규칙으로 넘긴다."""

import asyncio
import logging

from sqlalchemy.ext.asyncio import AsyncSession

from frontier_core.context.builder import build_task_request
from frontier_core.employees.models import Employee
from frontier_core.providers.base import AIProvider, AIProviderError
from frontier_core.tasks import service
from frontier_core.tasks.models import Task

logger = logging.getLogger(__name__)


async def execute_task(session: AsyncSession, provider: AIProvider, task: Task) -> Task:
    employee = await session.get(Employee, task.employee_id)
    if employee is None or not employee.is_active:
        # 재시도해도 소용없으므로 바로 실패 처리
        return await service.fail_or_retry(session, task, f"employee {task.employee_id} unavailable", final=True)

    request = build_task_request(employee.role, task.title, task.instruction, metadata={"task_id": str(task.id)})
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
    }
    return await service.complete_task(
        session, task, response.content, meta, response.input_tokens + response.output_tokens
    )
