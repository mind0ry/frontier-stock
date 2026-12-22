"""관측성 공통 설정: JSON 구조화 로그, 요청 ID(X-Request-ID) 전파, Prometheus 지표(/metrics), 접근 로그 미들웨어.

세 서비스가 같은 구조의 파일을 각자 가진다(소스 공유 금지). 지표 라벨의 path는 라우트 템플릿을 써서 카디널리티를 제한한다.
"""

import asyncio
import json
import logging
import sys
import time
import uuid
from collections.abc import Awaitable, Callable
from datetime import datetime, timezone

from fastapi import FastAPI, Request, Response
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Gauge, Histogram, generate_latest

SERVICE = "core"

REQUESTS = Counter("http_requests_total", "HTTP 요청 수", ["service", "method", "path", "status"])
LATENCY = Histogram("http_request_duration_seconds", "HTTP 요청 처리 시간(초)", ["service", "method", "path"])
QUEUE_ITEMS = Gauge("queue_items", "대기열 항목 수", ["service", "queue", "status"])
QUEUE_OLDEST = Gauge("queue_oldest_due_seconds", "실행할 때가 됐는데 가장 오래 밀린 시간(초)", ["service", "queue"])
DB_UP = Gauge("database_up", "상태 지표용 DB 조회 성공 여부", ["service"])
# 지표·접근 로그에서 제외할 경로 (헬스체크 소음 방지)
_QUIET_PATHS = {"/health", "/ready", "/metrics"}


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts": datetime.fromtimestamp(record.created, timezone.utc).isoformat(),
            "level": record.levelname,
            "service": SERVICE,
            "logger": record.name,
            "message": record.getMessage(),
        }
        for key in ("request_id", "method", "path", "status", "duration_ms"):
            if hasattr(record, key):
                payload[key] = getattr(record, key)
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False)


def configure_logging(level: str = "INFO") -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(level)


def set_queue(queue: str, counts: dict[str, int], oldest_due_seconds: float) -> None:
    """상태별 건수를 갱신한다. 이번에 없는 상태는 0으로 만든다."""
    for status in {"queued", "pending", "running", "succeeded", "sent", "failed", "cancelled"} | set(counts):
        QUEUE_ITEMS.labels(SERVICE, queue, status).set(counts.get(status, 0))
    QUEUE_OLDEST.labels(SERVICE, queue).set(oldest_due_seconds)


def install(app: FastAPI, collect: Callable[[], Awaitable[None]] | None = None) -> None:
    """collect: /metrics를 읽을 때마다 DB 상태 지표를 갱신하는 함수. 실패하면 database_up=0만 남긴다."""
    access_log = logging.getLogger(f"{SERVICE}.access")

    @app.middleware("http")
    async def observe(request: Request, call_next):
        rid = request.headers.get("x-request-id") or uuid.uuid4().hex
        request.state.request_id = rid
        start = time.perf_counter()
        status = 500
        try:
            response = await call_next(request)
            status = response.status_code
            response.headers["X-Request-ID"] = rid
            return response
        finally:
            route = request.scope.get("route")
            path = getattr(route, "path", "unmatched")
            elapsed = time.perf_counter() - start
            if path not in _QUIET_PATHS:
                REQUESTS.labels(SERVICE, request.method, path, str(status)).inc()
                LATENCY.labels(SERVICE, request.method, path).observe(elapsed)
                access_log.info(
                    "request",
                    extra={
                        "request_id": rid,
                        "method": request.method,
                        "path": path,
                        "status": status,
                        "duration_ms": round(elapsed * 1000, 1),
                    },
                )

    @app.get("/metrics", include_in_schema=False)
    async def metrics() -> Response:
        if collect is not None:
            try:
                await asyncio.wait_for(collect(), timeout=5)
                DB_UP.labels(SERVICE).set(1)
            except Exception as exc:
                logging.getLogger(__name__).warning("queue metrics unavailable: %s", type(exc).__name__)
                DB_UP.labels(SERVICE).set(0)
        return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
