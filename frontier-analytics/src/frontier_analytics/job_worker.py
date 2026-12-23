"""장기 작업 worker 프로세스 (`python -m frontier_analytics.job_worker`): 정기 일정 확인 → 작업 임대 → 실행(임대 자동 연장) → 결과 저장 반복.

API와 같은 이미지에서 별도 명령으로 실행한다. 종료 신호를 받으면 실행 중인 작업을 마치고 끝낸다.
강제 종료되면 임대 만료 후 다시 실행된다.
"""

import logging
import signal
import threading
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager

from sqlalchemy.orm import Session

from frontier_analytics.config import Settings, get_settings
from frontier_analytics.db import _session_factory
from frontier_analytics.errors import DomainError, UpstreamError
from frontier_analytics.jobs import schedules, service
from frontier_analytics.jobs.handlers import JOB_KINDS
from frontier_analytics.observability import configure_logging

logger = logging.getLogger("analytics.jobs")
SessionFactory = Callable[[], Session]


@contextmanager
def _heartbeat(sessions: SessionFactory, job_id: uuid.UUID, token: uuid.UUID, lease_seconds: int) -> Iterator[None]:
    """작업이 도는 동안 임대 시간의 1/3마다 임대를 연장한다."""
    done = threading.Event()

    def beat() -> None:
        while not done.wait(lease_seconds / 3):
            try:
                with sessions() as session:
                    if not service.extend_lease(session, job_id, token, lease_seconds):
                        logger.warning("lease lost for job %s", job_id)
                        return
            except Exception:
                logger.exception("lease extension failed for job %s", job_id)

    thread = threading.Thread(target=beat, name=f"lease-{job_id}", daemon=True)
    thread.start()
    try:
        yield
    finally:
        done.set()
        thread.join(timeout=5)


def run_once(sessions: SessionFactory, settings: Settings) -> bool:
    """작업 하나를 처리한다. 반환: 처리한 작업이 있었는지."""
    with sessions() as session:
        job = service.claim(session, settings.job_lease_seconds)
    if job is None:
        return False
    logger.info("job %s (%s) attempt %s/%s", job.id, job.kind, job.attempts, job.max_attempts)
    result, error, retryable = None, None, False
    try:
        spec = JOB_KINDS[job.kind]
        with _heartbeat(sessions, job.id, job.lease_token, settings.job_lease_seconds), sessions() as session:
            result = spec.run(session, spec.schema.model_validate(job.params), settings, job.id)
    except DomainError as exc:
        error, retryable = f"{exc.code}: {exc.message}", isinstance(exc, UpstreamError)
    except Exception as exc:
        logger.exception("job %s failed", job.id)
        error, retryable = repr(exc), True
    with sessions() as session:
        status = service.finish(session, job.id, job.lease_token, result=result, error=error, retryable=retryable)
    if status is None:
        logger.warning("job %s result discarded: lease was lost", job.id)
    else:
        logger.info("job %s -> %s", job.id, status)
    return True


def main() -> None:
    configure_logging()
    settings = get_settings()
    stop = threading.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: stop.set())
    logger.info("job worker started")
    while not stop.is_set():
        try:
            with _session_factory()() as session:
                if count := schedules.enqueue_due(session):
                    logger.info("scheduled jobs enqueued: %s", count)
            busy = run_once(_session_factory(), settings)
        except Exception:
            logger.exception("job worker iteration failed")
            busy = False
        if not busy:
            stop.wait(settings.job_poll_seconds)
    logger.info("job worker stopped")


if __name__ == "__main__":
    main()
