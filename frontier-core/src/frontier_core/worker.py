"""업무 worker 프로세스 (`python -m frontier_core.worker`): 정기 일정 확인 → 학습 후보(memory outbox) 전달
→ 끝난 이벤트 분석을 판단 업무로 연결 → 재생 비교를 한 단계 진행 → 업무 하나 임대 → 실행을 반복한다.
할 일이 없으면 판단 복기와 교훈 재확인 업무를 만든다. 일정 간격으로 대기 중인 모의 주문 확인과 투자 판단 평가도 실행한다.

API와 같은 이미지에서 별도 명령으로 실행한다. 동시 실행 수는 1(MASTER_PROMPT §4 초기 AI worker 1개).
SIGTERM/SIGINT를 받으면 현재 업무를 마친 뒤 종료한다.
"""

import asyncio
import logging
import os
import signal
import socket

from frontier_core.academy.learning import publish_batch
from frontier_core.academy.lesson_checks import plan_checks
from frontier_core.academy.retrospective import plan_retrospectives
from frontier_core.clients.analytics import AnalyticsClient
from frontier_core.clients.memory import MemoryClient
from frontier_core.config import get_settings
from frontier_core.context.gather import Limits
from frontier_core.db import session_factory
from frontier_core.decisions.routes import plan_decisions
from frontier_core.decisions.service import refresh_pending
from frontier_core.evaluation.service import evaluate_due
from frontier_core.meetings.service import settle_abandoned
from frontier_core.observability import configure_logging
from frontier_core.providers import get_provider
from frontier_core.replay.service import advance_comparisons
from frontier_core.tasks import service
from frontier_core.tasks.executor import execute_task

logger = logging.getLogger("core.worker")


async def run_once(worker_id: str, memory_client: MemoryClient | None = None, analytics: AnalyticsClient | None = None) -> bool:
    """일정 확인 + 학습 후보 전달 + 업무 1건 처리. 반환: 바로 이어서 할 일이 있으면 True."""
    settings = get_settings()
    async with session_factory()() as session:
        if settings.scheduler_enabled:
            created = await service.run_due_schedules(
                session, is_session=analytics.is_session if analytics else None)
            if created:
                logger.info("scheduled tasks created: %d", created)
        if memory_client is not None:
            counts = await publish_batch(session, memory_client, create_reviews=settings.memory_review_tasks_enabled)
            if any(counts.values()):
                logger.info("memory outbox: %s", counts)
        if planned := await plan_decisions(session):
            logger.info("decision tasks created: %d", planned)
        progressed = analytics is not None and await advance_comparisons(session, analytics)
        provider = get_provider(settings)
        task = await service.claim_next(session, worker_id)
        if settled := await settle_abandoned(session):
            logger.warning("abandoned meetings: %d", settled)
        if task is None:
            if progressed:
                return True
            # 학습은 다른 할 일이 없을 때만 한다
            planned = await plan_retrospectives(session, settings.retrospective_horizon_days)
            planned += await plan_checks(session, provider.name, provider.model, settings.ai_model_cutoffs)
            if planned:
                logger.info("learning tasks created: %d", planned)
            return planned > 0
        task_id = task.id
        logger.info("task claimed: %s (%s, attempt %d)", task_id, task.employee_id, task.attempts)
        result = await execute_task(
            session,
            provider,
            task,
            learning=settings.memory_learning_enabled,
            memory_client=memory_client,
            limits=Limits.from_settings(settings),
            analytics_client=analytics,
            include_synthetic=settings.allow_synthetic_market_data,
            cutoffs=settings.ai_model_cutoffs,
        )
        if result is None:
            logger.warning("task %s result discarded: lease was lost", task_id)
        else:
            logger.info("task finished: %s -> %s", task_id, result.status)
        return True


async def check_paper_orders(analytics: AnalyticsClient) -> None:
    """다음 장 시가를 기다리는 모의 주문의 결과를 판단에 반영한다. 실패해도 업무 처리는 계속한다."""
    try:
        async with session_factory()() as session:
            counts = await refresh_pending(session, analytics)
        if any(counts.values()):
            logger.info("paper orders checked: %s", counts)
    except Exception:
        logger.exception("paper order check failed")


async def evaluate_decisions(analytics: AnalyticsClient, allow_synthetic: bool) -> None:
    """기간이 지난 투자 판단을 평가한다. 실패해도 업무 처리는 계속한다."""
    try:
        async with session_factory()() as session:
            counts = await evaluate_due(session, analytics, allow_synthetic)
        if any(counts.values()):
            logger.info("decision evaluations: %s", counts)
    except Exception:
        logger.exception("decision evaluation failed")


async def main() -> None:
    configure_logging()
    settings = get_settings()
    worker_id = f"{socket.gethostname()}:{os.getpid()}"
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        try:
            loop.add_signal_handler(sig, stop.set)
        except NotImplementedError:  # Windows 로컬 실행
            pass
    memory_client = (
        MemoryClient(settings.memory_url, settings.http_timeout_seconds, token=settings.memory_api_token)
        if settings.memory_learning_enabled
        or max(settings.task_memory_context_limit, settings.task_document_context_limit,
               settings.task_relation_context_limit) > 0
        else None
    )
    analytics = AnalyticsClient(
        settings.analytics_url, settings.http_timeout_seconds, token=settings.analytics_api_token
    )
    interval = settings.decision_evaluation_interval_seconds
    next_evaluation = loop.time()
    logger.info("worker started: %s", worker_id)
    while not stop.is_set():
        if interval > 0 and loop.time() >= next_evaluation:
            await check_paper_orders(analytics)
            await evaluate_decisions(analytics, settings.allow_synthetic_market_data)
            next_evaluation = loop.time() + interval
        try:
            worked = await run_once(worker_id, memory_client, analytics)
        except Exception:
            # DB 일시 장애 등: 로그만 남기고 잠시 후 재시도한다.
            logger.exception("worker iteration failed")
            worked = False
        if not worked:
            try:
                await asyncio.wait_for(stop.wait(), timeout=settings.worker_poll_seconds)
            except TimeoutError:
                pass
    if memory_client is not None:
        await memory_client.aclose()
    await analytics.aclose()
    logger.info("worker stopped: %s", worker_id)


if __name__ == "__main__":
    asyncio.run(main())
