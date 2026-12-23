"""FastAPI 앱 진입점. 내부 토큰 인증, 관측성(요청 ID·JSON 로그·/metrics), /health, /ready, /api/v1/status, 기억·문서·지식 그래프·기억 통합 API 라우터 등록."""

import threading
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from sqlalchemy import text

from frontier_memory.api.consolidation import router as consolidation_router
from frontier_memory.api.documents import router as documents_router
from frontier_memory.api.graph import router as graph_router
from frontier_memory.api.memories import router as memories_router
from frontier_memory.config import get_settings
from frontier_memory.db import _session_factory, get_engine
from frontier_memory.documents import backfill
from frontier_memory.embeddings import get_embedder
from frontier_memory.observability import configure_logging, install
from frontier_memory.security import install_auth

configure_logging()


@asynccontextmanager
async def lifespan(_: FastAPI):
    """임베딩을 미룬 문서 청크를 채우는 보조 스레드를 앱과 함께 켜고 끈다."""
    settings, stop = get_settings(), threading.Event()
    if settings.embedding_backfill_poll_seconds > 0:
        threading.Thread(
            target=backfill.run, name="embedding-backfill", daemon=True,
            args=(_session_factory(), lambda: get_embedder(settings), stop, settings.embedding_backfill_poll_seconds),
        ).start()
    yield
    stop.set()


app = FastAPI(title="frontier-memory", version="0.2.0", lifespan=lifespan)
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
