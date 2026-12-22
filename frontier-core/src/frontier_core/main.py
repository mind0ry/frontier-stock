"""FastAPI 앱 진입점: 수명 주기(memory·analytics 클라이언트 생성·종료), 관측성(요청 ID·JSON 로그·/metrics), /health·/ready·/api/v1/status, 직원·대화·업무·이벤트·투자 판단 라우터 등록."""

from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from sqlalchemy import text

from frontier_core.api.conversations import router as conversations_router
from frontier_core.api.decisions import router as decisions_router
from frontier_core.api.employees import router as employees_router
from frontier_core.api.events import router as events_router
from frontier_core.api.tasks import router as tasks_router
from frontier_core.clients.analytics import AnalyticsClient
from frontier_core.clients.memory import MemoryClient
from frontier_core.config import get_settings
from frontier_core.db import get_engine
from frontier_core.observability import configure_logging, install


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    app.state.memory_client = MemoryClient(settings.memory_url, settings.http_timeout_seconds)
    app.state.analytics_client = AnalyticsClient(settings.analytics_url, settings.http_timeout_seconds)
    yield
    await app.state.memory_client.aclose()
    await app.state.analytics_client.aclose()


configure_logging()
app = FastAPI(title="frontier-core", version="0.2.0", lifespan=lifespan)
install(app)
app.include_router(employees_router)
app.include_router(conversations_router)
app.include_router(tasks_router)
app.include_router(events_router)
app.include_router(decisions_router)


@app.get("/health")
def health():
    return {"service": "core", "status": "ok"}


@app.get("/ready")
async def ready():
    try:
        async with get_engine().connect() as conn:
            await conn.execute(text("SELECT 1"))
    except Exception:
        raise HTTPException(503, "database unavailable")
    return {"status": "ready"}


@app.get("/api/v1/status")
def status():
    settings = get_settings()
    return {"service": "core", "stage": "phase1-dev", "live_trading": False, "ai_provider": settings.ai_provider}
