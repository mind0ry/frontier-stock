"""FastAPI 앱 진입점. 관측성(요청 ID·JSON 로그·/metrics), /health, /ready, /api/v1/status, 기억 API 라우터 등록."""

from fastapi import FastAPI, HTTPException
from sqlalchemy import text

from frontier_memory.api.memories import router as memories_router
from frontier_memory.db import get_engine
from frontier_memory.observability import configure_logging, install

configure_logging()
app = FastAPI(title="frontier-memory", version="0.2.0")
install(app)
app.include_router(memories_router)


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
