"""업무 worker 프로세스 (`python -m frontier_core.worker`): 정기 일정 확인 → 업무 하나 임대 → 실행을 반복한다.

API와 같은 이미지에서 별도 명령으로 실행한다. 동시 실행 수는 1(MASTER_PROMPT §4 초기 AI worker 1개).
SIGTERM/SIGINT를 받으면 현재 업무를 마친 뒤 종료한다.
"""

import asyncio
import logging
import os
import signal
import socket

from frontier_core.config import get_settings
from frontier_core.db import _session_factory
from frontier_core.observability import configure_logging
from frontier_core.providers import get_provider
from frontier_core.tasks import service
from frontier_core.tasks.executor import execute_task

logger = logging.getLogger("core.worker")


async def run_once(worker_id: str) -> bool:
    """일정 확인 + 업무 1건 처리. 반환: 업무를 처리했으면 True."""
    settings = get_settings()
    async with _session_factory()() as session:
        if settings.scheduler_enabled:
            created = await service.run_due_schedules(session)
            if created:
                logger.info("scheduled tasks created: %d", created)
        task = await service.claim_next(session, worker_id)
        if task is None:
            return False
        logger.info("task claimed: %s (%s, attempt %d)", task.id, task.employee_id, task.attempts)
        task = await execute_task(session, get_provider(settings), task)
        logger.info("task finished: %s -> %s", task.id, task.status)
        return True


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
    logger.info("worker started: %s", worker_id)
    while not stop.is_set():
        try:
            worked = await run_once(worker_id)
        except Exception:
            # DB 일시 장애 등: 로그만 남기고 잠시 후 재시도한다.
            logger.exception("worker iteration failed")
            worked = False
        if not worked:
            try:
                await asyncio.wait_for(stop.wait(), timeout=settings.worker_poll_seconds)
            except TimeoutError:
                pass
    logger.info("worker stopped: %s", worker_id)


if __name__ == "__main__":
    asyncio.run(main())
