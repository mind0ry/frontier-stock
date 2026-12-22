"""과거 구간 재생(replay): 저장된 시장 이벤트를 available_at 순서대로 다시 발행해 core가 가상 시각(as_of) 기준으로 업무를 재현하게 한다.

재생 이벤트는 원본과 다른 event_id(uuid5(run_id, 원본 id))를 써서 core의 중복 제거와 충돌하지 않게 하고,
mode="replay"·replay_run_id·as_of(= 원본 available_at)를 붙여 outbox로 보낸다. 원본 이벤트·일봉은 바꾸지 않는다.
"""

import uuid
from datetime import date, datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from frontier_analytics.errors import DomainError, NotFound
from frontier_analytics.events.models import MarketEvent, OutboxMessage
from frontier_analytics.events.service import DESTINATION_CORE, to_contract
from frontier_analytics.replay.models import ReplayRun

MAX_EVENTS_PER_RUN = 5000


def replay_payload(event: MarketEvent, run_id: uuid.UUID) -> dict:
    body = to_contract(event)
    body.update(
        event_id=str(uuid.uuid5(run_id, str(event.event_id))),
        mode="replay",
        replay_run_id=str(run_id),
        as_of=event.available_at.isoformat(),
        trace_id=str(run_id)[:64],
    )
    return body


def start_replay(
    session: Session,
    instrument_ids: list[str],
    start: date,
    end: date,
    data_source: str,
    publish: bool = True,
) -> ReplayRun:
    """이벤트를 시점 순으로 모아 replay 실행을 기록하고, publish=True면 outbox에 재생 메시지를 넣는다."""
    if end < start:
        raise DomainError("end must not be before start")
    events = list(
        session.scalars(
            select(MarketEvent)
            .where(
                MarketEvent.instrument_id.in_(instrument_ids),
                MarketEvent.data_source == data_source,
                MarketEvent.trade_date >= start,
                MarketEvent.trade_date <= end,
            )
            .order_by(MarketEvent.available_at, MarketEvent.instrument_id, MarketEvent.type)
            .limit(MAX_EVENTS_PER_RUN + 1)
        )
    )
    if len(events) > MAX_EVENTS_PER_RUN:
        raise DomainError(f"too many events (> {MAX_EVENTS_PER_RUN}); narrow the range")
    run = ReplayRun(
        id=uuid.uuid4(),
        instrument_ids=instrument_ids,
        start=start,
        end=end,
        data_source=data_source,
        status="published" if publish else "planned",
        events_total=len(events),
        timeline=[
            {"as_of": e.available_at.isoformat(), "type": e.type, "instrument_id": e.instrument_id,
             "trade_date": e.trade_date.isoformat(), "source_event_id": str(e.event_id)}
            for e in events[:500]
        ],
    )
    session.add(run)
    session.flush()
    if publish:
        for event in events:
            session.add(
                OutboxMessage(
                    event_id=event.event_id,
                    destination=DESTINATION_CORE,
                    status="pending",
                    attempts=0,
                    replay_run_id=run.id,
                    payload=replay_payload(event, run.id),
                )
            )
    run.finished_at = datetime.now(timezone.utc)
    session.commit()
    session.refresh(run)
    return run


def get_run(session: Session, run_id: uuid.UUID) -> ReplayRun:
    run = session.get(ReplayRun, run_id)
    if run is None:
        raise NotFound(f"replay run {run_id} not found")
    return run
