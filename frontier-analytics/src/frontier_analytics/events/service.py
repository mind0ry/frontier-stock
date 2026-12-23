"""이벤트 저장·조회: 감지된 이벤트를 중복 없이 저장하고 같은 트랜잭션에 outbox 행을 만든다. 계약(market-event v1) 형식 변환도 담당한다."""

import uuid
from collections.abc import Sequence
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from frontier_analytics.events.detector import BarPoint, DetectedEvent, Thresholds, detect
from frontier_analytics.events.models import MarketEvent, OutboxMessage
from frontier_analytics.storage.adjustments import adjusted_bars
from frontier_analytics.storage.market_data import DailyBarRecord

DESTINATION_CORE = "core"
SCHEMA_VERSION = "1"


def record_events(
    session: Session, detected: Sequence[DetectedEvent], synthetic_sources: Sequence[str], trace_id: str | None = None
) -> int:
    """새 이벤트만 저장하고 outbox에 넣는다 (커밋은 호출자 책임). 반환: 새로 저장한 이벤트 수."""
    created = 0
    for event in detected:
        stmt = (
            insert(MarketEvent)
            .values(
                event_id=uuid.uuid4(),
                type=event.type,
                instrument_id=event.instrument_id,
                trade_date=event.trade_date,
                occurred_at=event.occurred_at,
                available_at=event.available_at,
                data_source=event.data_source,
                synthetic=event.data_source in synthetic_sources,
                payload=event.payload,
                dedupe_key=event.dedupe_key,
                trace_id=trace_id,
            )
            .on_conflict_do_nothing(constraint="uq_market_events_key")
            .returning(MarketEvent.event_id)
        )
        event_id = session.execute(stmt).scalar()
        if event_id is None:
            continue
        session.add(OutboxMessage(event_id=event_id, destination=DESTINATION_CORE, status="pending", attempts=0))
        created += 1
    return created


def detect_stored(
    session: Session, instrument_id: str, source: str, start: date, end: date, thresholds: Thresholds,
) -> list[DetectedEvent]:
    """저장된 일봉(앞쪽 여유 구간 포함)으로 [start, end] 구간의 이벤트를 감지한다. 저장하지 않는다."""
    lookback_start = start - timedelta(days=thresholds.volume_window * 2 + 10)
    rows = list(session.scalars(
        select(DailyBarRecord)
        .where(
            DailyBarRecord.instrument_id == instrument_id,
            DailyBarRecord.source == source,
            DailyBarRecord.adjusted.is_(False),
            DailyBarRecord.trade_date >= lookback_start,
            DailyBarRecord.trade_date <= end,
        )
        .order_by(DailyBarRecord.trade_date)
    ))
    # 액면분할 등을 가격 급변으로 오해하지 않도록 조정한 가격으로 감지한다
    points = [
        BarPoint(r.instrument_id, r.trade_date, r.close, r.volume, r.available_at, r.source)
        for r in adjusted_bars(session, rows)
    ]
    return [e for e in detect(points, thresholds) if start <= e.trade_date <= end]


def detect_and_record(
    session: Session,
    instrument_id: str,
    source: str,
    start: date,
    end: date,
    thresholds: Thresholds,
    synthetic_sources: Sequence[str],
    trace_id: str | None = None,
) -> int:
    """[start, end] 구간의 이벤트를 감지해 기록한다."""
    detected = detect_stored(session, instrument_id, source, start, end, thresholds)
    return record_events(session, detected, synthetic_sources, trace_id)


def to_contract(event: MarketEvent) -> dict:
    """market-event v1 계약 형식 (frontier-analytics/contracts/events/market-event-v1.schema.json)."""
    return {
        "event_id": str(event.event_id),
        "schema_version": SCHEMA_VERSION,
        "source_service": "analytics",
        "type": event.type,
        "instrument_id": event.instrument_id,
        "trade_date": event.trade_date.isoformat(),
        "occurred_at": event.occurred_at.isoformat(),
        "available_at": event.available_at.isoformat(),
        "synthetic": event.synthetic,
        "data_source": event.data_source,
        "payload": event.payload,
        "trace_id": event.trace_id,
        "mode": "observed",
        "replay_run_id": None,
        "as_of": None,
    }


def list_events(
    session: Session, instrument_id: str | None = None, event_type: str | None = None, limit: int = 100
) -> list[MarketEvent]:
    query = select(MarketEvent).order_by(MarketEvent.trade_date.desc(), MarketEvent.type).limit(limit)
    if instrument_id:
        query = query.where(MarketEvent.instrument_id == instrument_id)
    if event_type:
        query = query.where(MarketEvent.type == event_type)
    return list(session.scalars(query))
