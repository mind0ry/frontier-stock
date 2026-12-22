"""이벤트 API: 감지된 시장 이벤트 목록(`GET /api/v1/events`), outbox 상태 집계(`GET /api/v1/outbox/stats`)."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from frontier_analytics.api.schemas import MarketEventOut
from frontier_analytics.db import get_session
from frontier_analytics.events.models import OutboxMessage
from frontier_analytics.events.service import list_events

router = APIRouter(prefix="/api/v1", tags=["events"])
SessionDep = Annotated[Session, Depends(get_session)]


@router.get("/events", response_model=list[MarketEventOut])
def events(
    session: SessionDep,
    instrument_id: str | None = None,
    type: Literal["price_jump", "volume_spike", "disclosure", "news"] | None = None,
    limit: Annotated[int, Query(ge=1, le=1000)] = 100,
):
    return list_events(session, instrument_id, type, limit)


@router.get("/outbox/stats", response_model=dict[str, int])
def outbox_stats(session: SessionDep):
    rows = session.execute(select(OutboxMessage.status, func.count()).group_by(OutboxMessage.status)).all()
    return {"pending": 0, "sent": 0, "failed": 0, **{status: count for status, count in rows}}
