"""수집·공급자 API: 공급자 목록, 종목 마스터 수집, 일봉 수집 실행(현재 동기 실행), 수집 실행 기록 조회."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from frontier_analytics.api.schemas import (
    DailyBarIngestRequest,
    IngestionRunOut,
    InstrumentIngestRequest,
    ProviderOut,
)
from frontier_analytics.collectors.batch import ingest_daily_bars, ingest_instruments
from frontier_analytics.collectors.models import IngestionRun
from frontier_analytics.config import Settings, event_thresholds, get_settings
from frontier_analytics.db import get_session
from frontier_analytics.errors import DomainError, NotFound, to_http
from frontier_analytics.providers.registry import SYNTHETIC_SOURCES, get_provider, is_configured, list_providers

router = APIRouter(prefix="/api/v1", tags=["ingestion"])
SessionDep = Annotated[Session, Depends(get_session)]
SettingsDep = Annotated[Settings, Depends(get_settings)]


@router.get("/providers", response_model=list[ProviderOut])
def providers(settings: SettingsDep):
    return [
        ProviderOut(
            name=info.name,
            description=info.description,
            markets=list(info.markets),
            datasets=list(info.datasets),
            synthetic=info.synthetic,
            requires_api_key=info.requires_api_key,
            delay=info.delay,
            rate_limit=info.rate_limit,
            storage_allowed=info.storage_allowed,
            automated_trading_allowed=info.automated_trading_allowed,
            verified=info.verified,
            implemented=implemented,
            configured=is_configured(info.name, settings),
            notes=info.notes,
        )
        for info, implemented in list_providers()
    ]


@router.post("/ingestion/instruments", response_model=IngestionRunOut)
def run_instrument_ingestion(body: InstrumentIngestRequest, session: SessionDep, settings: SettingsDep):
    try:
        provider = get_provider(body.provider, settings, "instruments")
    except DomainError as exc:
        raise to_http(exc)
    return ingest_instruments(session, provider)


@router.post("/ingestion/daily-bars", response_model=IngestionRunOut)
def run_daily_bar_ingestion(body: DailyBarIngestRequest, session: SessionDep, settings: SettingsDep):
    try:
        provider = get_provider(body.provider, settings, "daily_bars")
    except DomainError as exc:
        raise to_http(exc)
    thresholds = event_thresholds(settings) if settings.event_detection_enabled else None
    return ingest_daily_bars(
        session, provider, body.instrument_ids, body.start, body.end, thresholds, SYNTHETIC_SOURCES
    )


@router.get("/ingestion/runs/{run_id}", response_model=IngestionRunOut)
def get_run(run_id: uuid.UUID, session: SessionDep):
    run = session.get(IngestionRun, run_id)
    if run is None:
        raise to_http(NotFound(f"ingestion run {run_id} not found"))
    return run
