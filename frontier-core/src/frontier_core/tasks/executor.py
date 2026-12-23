"""업무 실행기: 임대한 업무 하나를 담당 직원 역할로 AI 공급자에 보내고 결과를 저장한다(성공 시 학습 후보 outbox 기록). 타임아웃·공급자 오류는 재시도 규칙으로 넘긴다."""

import asyncio
import logging
from collections.abc import Mapping
from datetime import date, datetime, timezone

from sqlalchemy.ext.asyncio import AsyncSession

from frontier_core.academy import learning as learning_mod
from frontier_core.academy import lesson_checks, retrospective
from frontier_core.clients.analytics import AnalyticsClient
from frontier_core.clients.memory import MemoryClient
from frontier_core.context.builder import build_task_request
from frontier_core.context.market_context import (
    MACRO_ROLES,
    SCREENING_KEYWORD,
    fetch_macro_lines,
    fetch_market_lines,
    fetch_regime_lines,
    fetch_screening_lines,
)
from frontier_core.context.memory_context import fetch_memory_context
from frontier_core.context.reference_context import fetch_reference_context
from frontier_core.decisions import ai
from frontier_core.employees.models import Employee
from frontier_core.errors import DomainError, UpstreamError
from frontier_core.providers.base import AIProvider, AIProviderError
from frontier_core.tasks import service
from frontier_core.tasks.models import Task
from frontier_core.tasks.structured import InvalidAnswer, Prepared, number_items

logger = logging.getLogger(__name__)
# "스크리닝" 업무에 통화별로 붙일 종목 수
SCREENING_LIMIT = 10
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
    cutoffs: Mapping[str, date] | None = None,
) -> Task | None:
    """learning=True면 성공 결과를 memory 기억 후보로 outbox에 함께 기록한다.
    memory_client가 있으면 관련 기억(replay면 as_of까지)을 프롬프트에 넣는다. 기억 서비스 장애는 무시하고 진행한다.
    document_limit·relation_limit이 0보다 크면 관련 문서와 지식 그래프 관계를 참고 자료로 붙인다.
    analytics_client가 있으면 업무에 적힌 종목의 시세·재무를 최대 market_limit개까지, 시장 담당 직원에게는 시장 상태와 경제지표도,
    "스크리닝" 업무에는 종목 후보도 붙인다.
    판단·복기·교훈 재확인 업무는 답변을 검증하고, 통과한 것만 업무 완료와 같은 트랜잭션에서 저장한다."""
    employee = await session.get(Employee, task.employee_id)
    if employee is None or not employee.is_active:
        # 재시도해도 소용없으므로 바로 실패 처리
        return await service.fail_or_retry(session, task, f"employee {task.employee_id} unavailable", final=True)

    try:
        prepared = await _prepare(session, task, analytics_client, include_synthetic, cutoffs or {})
    except DomainError as exc:
        return await service.fail_or_retry(session, task, f"cannot prepare: {exc.message}", final=not isinstance(exc, UpstreamError))
    if prepared is not None and not prepared.gather_context:
        memory_client = analytics_client = None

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
            request_id=task.trace_id, as_of=as_of, data_source=task.params.get("data_source"),
        )
        context_info = {**context_info, **market_info}
        # analytics가 응답하지 않으면 다시 묻지 않는다
        extra = []
        if market_info["market_status"] == "ok":
            if employee.role in MACRO_ROLES:
                extra += [fetch_regime_lines(analytics_client, include_synthetic, task.trace_id, as_of),
                          fetch_macro_lines(analytics_client, include_synthetic, task.trace_id, as_of)]
            if SCREENING_KEYWORD in f"{task.title} {task.instruction}":
                extra.append(fetch_screening_lines(analytics_client, SCREENING_LIMIT, include_synthetic, task.trace_id, as_of))
        for lines, info in await asyncio.gather(*extra):
            references += lines
            context_info = {**context_info, **info}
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
