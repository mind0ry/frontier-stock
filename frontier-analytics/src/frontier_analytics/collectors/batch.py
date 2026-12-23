"""배치 수집 파이프라인: 공급자 호출 → 정규화(공급자 내부) → 품질 검사 → 저장 → 분할 등 가격 조정 비율 추출 → 이벤트 감지·outbox → 수집 실행 기록.

종목 하나가 실패해도 나머지는 계속 처리하고 상태를 partial로 남긴다. 품질 error 등급 일봉은 저장하지 않는다.
현재는 API 요청 안에서 동기 실행한다. 정기 실행·재시도는 procrastinate 도입 시 이 함수를 작업으로 감싼다.
"""

import logging
from dataclasses import asdict
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from frontier_analytics.collectors.models import IngestionRun
from frontier_analytics.events.detector import Thresholds
from frontier_analytics.events.service import detect_and_record
from frontier_analytics.data_quality.bars import check_series, has_error
from frontier_analytics.instruments.calendar import missing_sessions
from frontier_analytics.instruments.models import Instrument
from frontier_analytics.instruments.service import upsert_instrument
from frontier_analytics.providers.base import MarketDataProvider, ProviderError
from frontier_analytics.storage.adjustments import derive
from frontier_analytics.storage.adjustments import store as store_adjustments
from frontier_analytics.storage.market_data import query_bars, upsert_bars

logger = logging.getLogger(__name__)

# 실행 기록에 남길 품질 문제 최대 개수 (JSONB 비대화 방지)
MAX_RECORDED_ISSUES = 200
# 이미 저장된 앞뒤 일봉과 비교할 여유 (연휴·거래정지 고려)
ADJUSTMENT_MARGIN = timedelta(days=20)


def start_run(session: Session, provider: MarketDataProvider, dataset: str, params: dict) -> IngestionRun:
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


def finish_run(session: Session, run: IngestionRun, status: str, error: str | None = None) -> IngestionRun:
    run.status = status
    run.error = error
    run.finished_at = datetime.now(timezone.utc)
    session.commit()
    session.refresh(run)
    return run


def ingest_instruments(session: Session, provider: MarketDataProvider) -> IngestionRun:
    run = start_run(session, provider, "instruments", {})
    try:
        records = provider.list_instruments()
        # 종목마다 따로 조회하지 않도록 기존 종목을 한 번에 세션에 올려 둔다 (변수로 잡고 있어야 유지된다)
        existing = session.scalars(select(Instrument)).all()
        logger.info("instruments: %d known, %d received", len(existing), len(records))
        for record in records:
            upsert_instrument(session, record, commit=False)
        run.rows_received = run.rows_stored = len(records)
        return finish_run(session, run, "succeeded")
    except Exception as exc:
        session.rollback()
        logger.exception("instrument ingestion failed")
        return finish_run(session, run, "failed", repr(exc))


def _adjusted_closes(provider: MarketDataProvider, instrument_id: str, start: date, end: date) -> dict[date, Decimal]:
    """수정주가를 주지 않는 공급자면 빈 값. 기간 경계에서 생긴 조정도 찾도록 앞뒤로 여유를 둔다."""
    fetch = getattr(provider, "fetch_adjusted_closes", None)
    return fetch(instrument_id, start - ADJUSTMENT_MARGIN, end + ADJUSTMENT_MARGIN) if fetch else {}


def _missing_issue(instrument: Instrument, start: date, end: date, received: set[date]) -> list[dict]:
    """빠진 거래일을 종목당 경고 하나로 묶는다. 거래정지나 달력에 없는 임시 휴장일 수 있어 실패로 보지 않는다."""
    missing = missing_sessions(
        instrument.exchange, max(start, instrument.listed_on or start), min(end, instrument.delisted_on or end), received,
        datetime.now(timezone.utc),
    )
    if not missing:
        return []
    shown = ", ".join(d.isoformat() for d in missing[:10]) + (" ..." if len(missing) > 10 else "")
    return [{"instrument_id": instrument.instrument_id, "trade_date": missing[0].isoformat(), "severity": "warning",
             "code": "missing_sessions", "message": f"{len(missing)} sessions without bars: {shown}"}]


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
    run = start_run(
        session,
        provider,
        "daily_bars",
        {"instrument_ids": instrument_ids, "start": start.isoformat(), "end": end.isoformat()},
    )
    issues: list[dict] = []
    failed: list[str] = []
    try:
        for instrument_id in instrument_ids:
            instrument = session.get(Instrument, instrument_id)
            if instrument is None:
                failed.append(instrument_id)
                issues.append({"instrument_id": instrument_id, "severity": "error", "code": "unknown_instrument"})
                continue
            try:
                bars = provider.fetch_daily_bars(instrument_id, start, end)
                # 조정 여부를 모르면 분할을 급락으로 오해하므로, 수정주가를 못 받으면 이 종목은 실패로 본다
                closes = _adjusted_closes(provider, instrument_id, start, end) if bars else {}
            except ProviderError as exc:
                failed.append(instrument_id)
                issues.append({"instrument_id": instrument_id, "severity": "error", "code": "provider_error",
                               "message": str(exc)})
                continue
            found = check_series(bars)
            accepted = [b for b in bars if not has_error(found, b.instrument_id, b.trade_date.isoformat())]
            upsert_bars(session, accepted, ingestion_run_id=str(run.id))
            if closes and accepted:
                stored = query_bars(session, instrument_id, start=min(closes), end=max(closes), sources=[accepted[0].source])
                store_adjustments(session, instrument_id, accepted[0].source,
                                  derive([(r.trade_date, r.close) for r in stored], closes, accepted[0].currency))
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
            if not provider.info.synthetic:
                issues.extend(_missing_issue(instrument, start, end, {b.trade_date for b in bars}))
    except Exception as exc:
        # 예상하지 못한 오류(DB 등): 실행 기록을 failed로 남기고 종료한다.
        session.rollback()
        logger.exception("daily bar ingestion failed")
        run.issues = issues[:MAX_RECORDED_ISSUES]
        return finish_run(session, run, "failed", repr(exc))

    run.issues = issues[:MAX_RECORDED_ISSUES]
    if failed and len(failed) == len(instrument_ids):
        status = "failed"
    elif failed or run.rows_rejected:
        status = "partial"
    else:
        status = "succeeded"
    return finish_run(session, run, status, f"failed instruments: {failed}" if failed else None)
