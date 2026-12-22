"""outbox publisher 프로세스 (`python -m frontier_analytics.outbox_worker`): 일정 간격으로 대기 이벤트를 core에 전달한다. API와 같은 이미지에서 별도 명령으로 실행."""

import logging
import signal
import threading

import httpx

from frontier_analytics.config import get_settings
from frontier_analytics.db import _session_factory
from frontier_analytics.events.publisher import publish_batch
from frontier_analytics.observability import configure_logging

logger = logging.getLogger("analytics.outbox")


def main() -> None:
    configure_logging()
    settings = get_settings()
    stop = threading.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: stop.set())
    logger.info("outbox publisher started (core=%s)", settings.core_url)
    headers = {"X-Caller-Service": "analytics"}
    if settings.core_api_token:
        headers["Authorization"] = f"Bearer {settings.core_api_token}"
    with httpx.Client(base_url=settings.core_url, timeout=settings.http_timeout_seconds, headers=headers) as client:
        while not stop.is_set():
            try:
                with _session_factory()() as session:
                    counts = publish_batch(session, client, settings.outbox_batch_size)
                if any(counts.values()):
                    logger.info("outbox batch: %s", counts)
                busy = counts["sent"] + counts["retry"] + counts["failed"] >= settings.outbox_batch_size
            except Exception:
                logger.exception("outbox iteration failed")
                busy = False
            if not busy:
                stop.wait(settings.outbox_poll_seconds)
    logger.info("outbox publisher stopped")


if __name__ == "__main__":
    main()
