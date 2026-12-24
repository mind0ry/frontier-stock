"""업무 실행기: 임대한 업무 하나를 담당 직원 역할로 AI 공급자에 보내고 결과를 저장한다(성공 시 학습 후보 outbox 기록).
타임아웃·공급자 오류는 재시도 규칙으로 넘긴다."""

import asyncio
import logging
import uuid
from collections.abc import Mapping
from datetime import date, datetime, timezone

from sqlalchemy.ext.asyncio import AsyncSession

from frontier_core.academy import learning as learning_mod
from frontier_core.academy import lesson_checks, retrospective
from frontier_core.clients.analytics import AnalyticsClient
from frontier_core.clients.memory import MemoryClient
from frontier_core.context.builder import build_task_request
from frontier_core.context.gather import Gathered, Limits, gather_context
from frontier_core.decisions import ai
from frontier_core.employees.models import Employee
from frontier_core.errors import DomainError, UpstreamError
from frontier_core.meetings import service as meetings
from frontier_core.meetings.models import Meeting
from frontier_core.providers.base import AIProvider, AIProviderError
from frontier_core.tasks import service
from frontier_core.tasks.models import Task
from frontier_core.tasks.structured import InvalidAnswer, Prepared, number_items

logger = logging.getLogger(__name__)
INVALID = "invalid answer: "


async def _prepare(
    session: AsyncSession, task: Task, analytics: AnalyticsClient | None, include_synthetic: bool, cutoffs: Mapping[str, date],
) -> Prepared | None:
    """정해진 형식으로 답해야 하는 업무만 준비한다."""
    if task.kind == "decision":
        return await ai.prepare(session, task, analytics, include_synthetic, cutoffs)
    if task.kind == "retrospective":
        return await retrospective.prepare(session, task, analytics)
    if task.kind == "lesson_check":
        return await lesson_checks.prepare(session, task)
    return None


async def _run_meeting(
    session: AsyncSession, provider: AIProvider, task: Task, memory_client: MemoryClient | None, analytics: AnalyticsClient | None,
    limits: Limits, include_synthetic: bool,
) -> Task | None:
    meeting = await session.get(Meeting, uuid.UUID(task.params["meeting_id"]))
    if meeting is None:
        return await service.fail_or_retry(session, task, "meeting not found", final=True)

    async def gather(topic: str) -> Gathered:
        return await gather_context(topic, meetings.SUMMARIZER_ID, "cio", memory_client, analytics, limits, include_synthetic,
                                    request_id=task.trace_id, from_ceo=True, meeting=True)
    try:
        await asyncio.wait_for(meetings.hold_meeting(session, provider, meeting, gather), timeout=task.timeout_seconds)
    except TimeoutError:
        # 회의 상태는 worker가 실패한 업무를 보고 정리한다
        return await service.fail_or_retry(session, task, f"timeout after {task.timeout_seconds}s", final=True)
    except UpstreamError as exc:
        return await service.fail_or_retry(session, task, exc.message, final=True)
    result = meeting.summary or f"회의가 중단됐다: {meeting.error}"
    return await service.complete_task(session, task, result, {"meeting_status": meeting.status}, meeting.tokens_used)


async def execute_task(
    session: AsyncSession,
    provider: AIProvider,
    task: Task,
    learning: bool = False,
    memory_client: MemoryClient | None = None,
    limits: Limits = Limits(),
    analytics_client: AnalyticsClient | None = None,
    include_synthetic: bool = False,
    cutoffs: Mapping[str, date] | None = None,
) -> Task | None:
    """learning=True면 성공 결과를 memory 기억 후보로 outbox에 함께 기록한다.
    memory_client와 analytics_client가 있으면 limits 안에서 관련 기억과 참고 자료를 붙인다(context/gather.py).
    서비스 장애는 무시하고 진행한다.
    판단·복기·교훈 재확인 업무는 답변을 검증하고, 통과한 것만 업무 완료와 같은 트랜잭션에서 저장한다."""
    employee = await session.get(Employee, task.employee_id)
    if employee is None or not employee.is_active:
        # 재시도해도 소용없으므로 바로 실패 처리
        return await service.fail_or_retry(session, task, f"employee {task.employee_id} unavailable", final=True)

    if task.kind == "meeting":
        return await _run_meeting(session, provider, task, memory_client, analytics_client, limits, include_synthetic)

    try:
        prepared = await _prepare(session, task, analytics_client, include_synthetic, cutoffs or {})
    except DomainError as exc:
        return await service.fail_or_retry(session, task, f"cannot prepare: {exc.message}", final=not isinstance(exc, UpstreamError))
    if prepared is not None and not prepared.gather_context:
        memory_client = analytics_client = None

    as_of = task.as_of.isoformat() if task.as_of else None
    gathered = await gather_context(
        f"{task.title} {task.instruction}", task.employee_id, employee.role, memory_client, analytics_client, limits, include_synthetic,
        request_id=task.trace_id, as_of=task.as_of, data_source=task.params.get("data_source"),
        from_ceo=task.origin == "ceo" and prepared is None,
    )
    memories, references, context_info = gathered.memories, gathered.references, gathered.info
    sources: dict[str, str] = {}
    guide = ""
    if prepared is not None:
        numbered, recalled = number_items([*prepared.references, *references], "R"), number_items(memories, "M")
        sources = {**numbered, **recalled}
        references, memories = ([f"[{key}] {text}" for key, text in items.items()] for items in (numbered, recalled))
        guide = prepared.format_guide
        if task.error and task.error.startswith(INVALID):
            guide += f"\n지난 답변은 다음 이유로 거절됐다. 고쳐서 다시 답하라: {task.error.removeprefix(INVALID)}"
    request = build_task_request(
        employee.role, task.title, task.instruction, metadata={"task_id": str(task.id)},
        memories=memories, as_of=as_of, references=references,
        format_guide=guide, response_format=prepared.response_format if prepared else "text",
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

    tokens = response.input_tokens + response.output_tokens
    if prepared is not None:
        try:
            answer = prepared.parse(response.content, sources)
        except InvalidAnswer as exc:
            logger.warning("task %s answer rejected: %s", task.id, exc)
            return await service.fail_or_retry(session, task, f"{INVALID}{exc}", final=exc.final, tokens=tokens, meta=meta)

        async def save(done: Task) -> None:
            await prepared.save(session, done, answer, meta)

        done = await service.complete_task(session, task, response.content, meta, tokens, on_success=save)
        if done is not None and done.status == "succeeded" and prepared.after_commit is not None:
            try:
                await prepared.after_commit(session, done)
            except Exception:
                # 업무 결과는 이미 저장됐다. 이어서 할 일은 worker가 주기적으로 다시 시도한다
                await session.rollback()
                logger.exception("task %s follow-up failed", done.id)
        return done

    def record_learning(done: Task) -> None:
        finished = datetime.now(timezone.utc)
        payload = learning_mod.task_result_candidate(done, response.content, response.provider, finished)
        learning_mod.enqueue(session, done, payload)

    return await service.complete_task(
        session,
        task,
        response.content,
        meta,
        tokens,
        on_success=record_learning if learning else None,
    )
