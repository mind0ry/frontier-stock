"""FastAPI 앱 진입점: 내부 토큰 인증, 관측성(요청 ID·JSON 로그·/metrics), /health·/ready·/api/v1/status,
종목·시세·시장 상태·스크리닝·수집·뉴스·이벤트·백테스트·모의투자·replay·장기 작업 라우터 등록."""

from fastapi import FastAPI, HTTPException
from sqlalchemy import text

from frontier_analytics.api.events import router as events_router
from frontier_analytics.api.ingestion import router as ingestion_router
from frontier_analytics.api.instruments import router as instruments_router
from frontier_analytics.api.job_schedules import router as job_schedules_router
from frontier_analytics.api.jobs import router as jobs_router
from frontier_analytics.api.macro import router as macro_router
from frontier_analytics.api.market import router as market_router
from frontier_analytics.api.market_calendar import router as market_calendar_router
from frontier_analytics.api.news import router as news_router
from frontier_analytics.api.pattern_studies import issue_router
from frontier_analytics.api.pattern_studies import router as pattern_studies_router
from frontier_analytics.api.replay import router as replay_router
from frontier_analytics.api.research import router as research_router
from frontier_analytics.db import get_engine
from frontier_analytics.observability import configure_logging, install
from frontier_analytics.queue_metrics import collect
from frontier_analytics.security import install_auth

configure_logging()
app = FastAPI(title="frontier-analytics", version="0.2.0")
install_auth(app)
install(app, collect)
app.include_router(instruments_router)
app.include_router(market_router)
app.include_router(market_calendar_router)
app.include_router(ingestion_router)
app.include_router(events_router)
app.include_router(news_router)
app.include_router(macro_router)
app.include_router(research_router)
app.include_router(pattern_studies_router)
app.include_router(issue_router)
app.include_router(replay_router)
app.include_router(jobs_router)
app.include_router(job_schedules_router)


@app.get("/health")
def health():
    return {"service": "analytics", "status": "ok"}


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
    return {"service": "analytics", "stage": "phase3-dev", "live_trading": False}
