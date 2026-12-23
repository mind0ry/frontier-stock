"""FastAPI 앱 진입점: 내부 토큰 인증, 관측성(요청 ID·JSON 로그·/metrics), /health·/ready·/api/v1/status, execution 라우터 등록."""

from fastapi import FastAPI, HTTPException
from sqlalchemy import text

from frontier_execution.api.routes import router
from frontier_execution.db import get_engine
from frontier_execution.observability import configure_logging, install
from frontier_execution.queue_metrics import collect
from frontier_execution.security import install_auth

configure_logging()
app = FastAPI(title="frontier-execution", version="0.1.0")
install_auth(app)
install(app, collect)
app.include_router(router)


@app.get("/health")
def health():
    return {"service": "execution", "status": "ok"}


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
    return {"service": "execution", "stage": "phase7-dev", "live_trading": False}
