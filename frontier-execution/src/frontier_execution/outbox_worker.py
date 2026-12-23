"""이벤트 전달 프로세스 (`python -m frontier_execution.outbox_worker`). core가 느리거나 멈춰도 주문 worker에 영향이 없도록 따로 돈다."""

import logging
import signal
import threading

import httpx

from frontier_execution.config import get_settings
from frontier_execution.db import _session_factory
from frontier_execution.events import publish_batch
from frontier_execution.observability import configure_logging

logger = logging.getLogger("execution.outbox")


def main() -> None:
    configure_logging()
    settings, stop = get_settings(), threading.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: stop.set())
    headers = {"X-Caller-Service": "execution"}
    if settings.core_api_token:
        headers["Authorization"] = f"Bearer {settings.core_api_token}"
    with httpx.Client(base_url=settings.core_url, timeout=settings.http_timeout_seconds, headers=headers) as client:
        while not stop.is_set():
            try:
                with _session_factory()() as session:
                    counts = publish_batch(session, client)
                if any(counts.values()):
                    logger.info("events: %s", counts)
            except Exception:
                logger.exception("event delivery failed")
            stop.wait(settings.outbox_poll_seconds)


if __name__ == "__main__":
    main()
