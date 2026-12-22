"""배치 수집 파이프라인: 공급자 호출 → 정규화(공급자 내부) → 품질 검사 → 저장 → 이벤트 감지·outbox → 수집 실행 기록.

종목 하나가 실패해도 나머지는 계속 처리하고 상태를 partial로 남긴다. 품질 error 등급 일봉은 저장하지 않는다.
현재는 API 요청 안에서 동기 실행한다. 정기 실행·재시도는 procrastinate 도입 시 이 함수를 작업으로 감싼다.
"""

import logging
from dataclasses import asdict
from datetime import date, datetime, timezone

from sqlalchemy.orm import Session

from frontier_analytics.collectors.models import IngestionRun
from frontier_analytics.events.detector import Thresholds
from frontier_analytics.events.service import detect_and_record
from frontier_analytics.data_quality.bars import check_series, has_error
from frontier_analytics.instruments.models import Instrument
from frontier_analytics.instruments.service import upsert_instrument
from frontier_analytics.providers.base import MarketDataProvider, ProviderError
from frontier_analytics.storage.market_data import upsert_bars

logger = logging.getLogger(__name__)

# 실행 기록에 남길 품질 문제 최대 개수 (JSONB 비대화 방지)
MAX_RECORDED_ISSUES = 200


def _start_run(session: Session, provider: MarketDataProvider, dataset: str, params: dict) -> IngestionRun:
    run = IngestionRun(
        provider=provider.info.name,
        dataset=dataset,
        params=params,
        status="running",
        issues=[],
        rows_received=0,
        rows_stored=0,
        rows_rejected=0,
        events_detected=0,
    )
    session.add(run)
    session.commit()
    return run


def _finish(session: Session, run: IngestionRun, status: str, error: str | None = None) -> IngestionRun:
    run.status = status
    run.error = error
    run.finished_at = datetime.now(timezone.utc)
    session.commit()
    session.refresh(run)
    return run


def ingest_instruments(session: Session, provider: MarketDataProvider) -> IngestionRun:
    run = _start_run(session, provider, "instruments", {})
    try:
        records = provider.list_instruments()
        for record in records:
            upsert_instrument(session, record, commit=False)
        run.rows_received = run.rows_stored = len(records)
        return _finish(session, run, "succeeded")
    except Exception as exc:
        session.rollback()
        logger.exception("instrument ingestion failed")
        return _finish(session, run, "failed", repr(exc))


def ingest_daily_bars(
    session: Session,
    provider: MarketDataProvider,
    instrument_ids: list[str],
    start: date,
    end: date,
    thresholds: Thresholds | None = None,
    synthetic_sources: tuple[str, ...] = (),
) -> IngestionRun:
    """thresholds를 주면 저장 후 이벤트 감지·outbox 기록까지 한다 (같은 트랜잭션)."""
    run = _start_run(
        session,
        provider,
        "daily_bars",
        {"instrument_ids": instrument_ids, "start": start.isoformat(), "end": end.isoformat()},
    )
    issues: list[dict] = []
    failed: list[str] = []
    try:
        for instrument_id in instrument_ids:
            if session.get(Instrument, instrument_id) is None:
                failed.append(instrument_id)
                issues.append({"instrument_id": instrument_id, "severity": "error", "code": "unknown_instrument"})
                continue
            try:
                bars = provider.fetch_daily_bars(instrument_id, start, end)
            except ProviderError as exc:
                failed.append(instrument_id)
                issues.append({"instrument_id": instrument_id, "severity": "error", "code": "provider_error",
                               "message": str(exc)})
                continue
            found = check_series(bars)
            accepted = [b for b in bars if not has_error(found, b.instrument_id, b.trade_date.isoformat())]
            upsert_bars(session, accepted, ingestion_run_id=str(run.id))
            if thresholds is not None and accepted:
                run.events_detected += detect_and_record(
                    session, instrument_id, accepted[0].source, start, end, thresholds, synthetic_sources,
                    trace_id=str(run.id),
                )
            session.commit()
            run.rows_received += len(bars)
            run.rows_stored += len(accepted)
            run.rows_rejected += len(bars) - len(accepted)
            issues.extend(asdict(i) for i in found)
    except Exception as exc:
        # 예상하지 못한 오류(DB 등): 실행 기록을 failed로 남기고 종료한다.
        session.rollback()
        logger.exception("daily bar ingestion failed")
        run.issues = issues[:MAX_RECORDED_ISSUES]
        return _finish(session, run, "failed", repr(exc))

    run.issues = issues[:MAX_RECORDED_ISSUES]
    if failed and len(failed) == len(instrument_ids):
        status = "failed"
    elif failed or run.rows_rejected:
        status = "partial"
    else:
        status = "succeeded"
    return _finish(session, run, status, f"failed instruments: {failed}" if failed else None)
