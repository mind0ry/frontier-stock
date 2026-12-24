"""FastAPI 앱 진입점: 수명 주기(memory·analytics·execution 클라이언트 생성·종료), 내부 토큰 인증, 관측성(요청 ID·JSON 로그·/metrics),
/health·/ready·/api/v1/status, 직원·대화·업무·이벤트·투자 판단·학습·회의·정책·판단 평가·재생 비교·CEO 화면(로그인·조회 대행) 라우터 등록."""

from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from sqlalchemy import text

from frontier_core.api.control import router as control_router
from frontier_core.api.conversations import router as conversations_router
from frontier_core.api.decisions import router as decisions_router
from frontier_core.api.employees import router as employees_router
from frontier_core.api.evaluations import router as evaluations_router
from frontier_core.api.events import router as events_router
from frontier_core.api.learning import router as learning_router
from frontier_core.api.market import router as market_router
from frontier_core.api.meetings import router as meetings_router
from frontier_core.api.policies import router as policies_router
from frontier_core.api.replay import router as replay_router
from frontier_core.api.session import router as session_router
from frontier_core.api.tasks import router as tasks_router
from frontier_core.clients.analytics import AnalyticsClient
from frontier_core.clients.execution import ExecutionClient
from frontier_core.clients.memory import MemoryClient
from frontier_core.config import get_settings
from frontier_core.db import get_engine
from frontier_core.observability import configure_logging, install
from frontier_core.queue_metrics import collect
from frontier_core.security import install_auth


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    app.state.memory_client = MemoryClient(
        settings.memory_url, settings.http_timeout_seconds, token=settings.memory_api_token
    )
    app.state.analytics_client = AnalyticsClient(
        settings.analytics_url, settings.http_timeout_seconds, token=settings.analytics_api_token
    )
    app.state.execution_client = ExecutionClient(
        settings.execution_url, settings.http_timeout_seconds, token=settings.execution_api_token
    ) if settings.execution_url else None
    yield
    if app.state.execution_client is not None:
        await app.state.execution_client.aclose()
    await app.state.memory_client.aclose()
    await app.state.analytics_client.aclose()


configure_logging()
app = FastAPI(title="frontier-core", version="0.2.0", lifespan=lifespan)
install_auth(app)
install(app, collect)
app.include_router(employees_router)
app.include_router(conversations_router)
app.include_router(tasks_router)
app.include_router(events_router)
app.include_router(decisions_router)
app.include_router(learning_router)
app.include_router(meetings_router)
app.include_router(policies_router)
app.include_router(evaluations_router)
app.include_router(session_router)
app.include_router(market_router)
app.include_router(control_router)
app.include_router(replay_router)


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
