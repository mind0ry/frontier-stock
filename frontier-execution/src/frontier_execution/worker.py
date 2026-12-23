"""주문 실행 worker (`python -m frontier_execution.worker`): 주문 전송·체결 반영과 주기적 계좌 대조.

PostgreSQL advisory lock으로 한 시점에 하나만 활동한다. 잠금을 가진 연결이 끊기면 즉시 멈추고 다시 잠금을 얻을 때까지 주문을 다루지 않는다.
"""

import logging
import signal
import threading
import time

from sqlalchemy import Connection, text

from frontier_execution.brokers.sim import SimBroker
from frontier_execution.config import get_settings
from frontier_execution.db import _session_factory, get_engine
from frontier_execution.observability import configure_logging
from frontier_execution.orders.executor import run_cycle
from frontier_execution.orders.reconcile import reconcile_all

logger = logging.getLogger("execution.worker")
LOCK_KEY = 7_340_001


def try_lock(connection: Connection) -> bool:
    """세션 단위 잠금이라 연결이 살아 있는 동안만 유지된다."""
    locked = connection.scalar(text("SELECT pg_try_advisory_lock(:key)"), {"key": LOCK_KEY})
    connection.commit()
    return bool(locked)


def _active(connection: Connection, stop: threading.Event) -> None:
    settings, sessions = get_settings(), _session_factory()
    broker = SimBroker(sessions, settings)
    next_reconcile = 0.0
    while not stop.is_set():
        # 잠금을 가진 연결이 끊겼으면 예외가 나서 활동을 멈춘다
        connection.execute(text("SELECT 1"))
        connection.commit()
        busy = run_cycle(sessions, broker, settings)
        if time.monotonic() >= next_reconcile:
            counts = reconcile_all(sessions, broker)
            if set(counts) - {"matched"}:
                logger.warning("reconciliation: %s", counts)
            next_reconcile = time.monotonic() + settings.reconcile_interval_seconds
        if not busy:
            stop.wait(settings.worker_poll_seconds)


def main() -> None:
    configure_logging()
    stop = threading.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: stop.set())
    waiting = False
    while not stop.is_set():
        try:
            with get_engine().connect() as connection:
                if try_lock(connection):
                    logger.info("execution worker active")
                    waiting = False
                    try:
                        _active(connection, stop)
                    finally:
                        # 풀로 돌려보내면 잠금이 남으므로 연결 자체를 닫는다
                        connection.invalidate()
                elif not waiting:
                    logger.info("another execution worker is active; standing by")
                    waiting = True
        except Exception:
            logger.exception("execution worker iteration failed")
        stop.wait(get_settings().worker_poll_seconds)
    logger.info("execution worker stopped")


if __name__ == "__main__":
    main()
