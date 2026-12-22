"""FastAPI 앱 진입점. 내부 토큰 인증, 관측성(요청 ID·JSON 로그·/metrics), /health, /ready, /api/v1/status, 기억·문서·지식 그래프·기억 통합 API 라우터 등록."""

from fastapi import FastAPI, HTTPException
from sqlalchemy import text

from frontier_memory.api.consolidation import router as consolidation_router
from frontier_memory.api.documents import router as documents_router
from frontier_memory.api.graph import router as graph_router
from frontier_memory.api.memories import router as memories_router
from frontier_memory.db import get_engine
from frontier_memory.observability import configure_logging, install
from frontier_memory.security import install_auth

configure_logging()
app = FastAPI(title="frontier-memory", version="0.2.0")
install_auth(app)
install(app)
app.include_router(memories_router)
app.include_router(documents_router)
app.include_router(graph_router)
app.include_router(consolidation_router)


@app.get("/health")
def health():
    return {"service": "memory", "status": "ok"}


@app.get("/ready")
def ready():
    try:
        with get_engine().connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception:
        raise HTTPException(503, "database unavailable")
    return {"status": "ready"}


@app.get("/api/v1/status")
def status():
    return {"service": "memory", "stage": "phase1-dev", "live_trading": False}
