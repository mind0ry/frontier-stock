"""경제지표 수집·조회: 새 관측값과 바뀐 값만 저장하고, as_of까지 알 수 있었던 최신 값과 변화(30일 전 대비, 물가는 전년 대비)를 준다."""

import logging
from collections import defaultdict
from collections.abc import Sequence
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from frontier_analytics.collectors.batch import finish_run, start_run
from frontier_analytics.collectors.models import IngestionRun
from frontier_analytics.macro.models import SERIES, MacroObservation, MacroPoint
from frontier_analytics.providers.base import MacroProvider, ProviderError

logger = logging.getLogger(__name__)
# 전년 같은 달과 비교할 수 있는 기간
HISTORY = timedelta(days=460)
_RATIO = Decimal("0.0001")


def changed_points(points: Sequence[MacroPoint], known: dict[tuple[str, date], Decimal], now: datetime) -> list[MacroPoint]:
    """저장할 값만 고른다. 이미 다른 값이 저장돼 있으면 개정된 것이므로 지금부터 알 수 있었던 값으로 본다."""
    result = []
    for p in points:
        value = p.value.quantize(Decimal("0.000001"))
        before = known.get((p.series_id, p.day))
        if before == value:
            continue
        available_at = p.available_at if before is None else now
        result.append(MacroPoint(p.series_id, p.day, value, p.source, available_at))
    return result


def ingest_macro(session: Session, provider: MacroProvider, lookback_days: int, now: datetime | None = None) -> IngestionRun:
    now = now or datetime.now(timezone.utc)
    start, end = (now - timedelta(days=lookback_days)).date(), now.date() + timedelta(days=1)
    run = start_run(session, provider, "macro", {"start": start.isoformat()})
    try:
        points = provider.fetch_macro(start, end)
        rows = session.execute(
            select(MacroObservation.series_id, MacroObservation.day, MacroObservation.value)
            .where(MacroObservation.source == provider.info.source, MacroObservation.day >= start.replace(day=1))
            .order_by(MacroObservation.available_at)
        )
        new = changed_points(points, {(r.series_id, r.day): r.value for r in rows}, now)
        session.add_all(MacroObservation(series_id=p.series_id, source=p.source, day=p.day, value=p.value,
                                         available_at=p.available_at, observed_at=now) for p in new)
        run.rows_received, run.rows_stored = len(points), len(new)
        return finish_run(session, run, "succeeded")
    except ProviderError as exc:
        session.rollback()
        return finish_run(session, run, "failed", str(exc))
    except Exception as exc:
        session.rollback()
        logger.exception("macro ingestion failed")
        return finish_run(session, run, "failed", type(exc).__name__)


def summarize(series_id: str, source: str, values: dict[date, Decimal], synthetic: bool) -> dict[str, Any]:
    """values: 날짜 → 그 시점에 알 수 있었던 값 (비어 있지 않아야 한다)."""
    series, day = SERIES[series_id], max(values)
    value = values[day]
    change = yoy = None
    if series.kind == "index":
        # 월간 지표라 전년 같은 달 1일이 정확히 있어야 비교한다
        before = values.get(day.replace(year=day.year - 1, day=1))
        yoy = (value / before - 1).quantize(_RATIO) if before else None
    else:
        past = [d for d in values if d <= day - timedelta(days=30)]
        change = value - values[max(past)] if past else None
    return {"series_id": series_id, "name": series.name, "unit": series.unit, "source": source, "synthetic": synthetic,
            "date": day, "value": value, "change_30d": change, "yoy": yoy}


def latest(
    session: Session, as_of: datetime | None, synthetic_sources: Sequence[str], include_synthetic: bool
) -> list[dict[str, Any]]:
    as_of = as_of or datetime.now(timezone.utc)
    query = (
        select(MacroObservation)
        .where(MacroObservation.available_at <= as_of, MacroObservation.day >= (as_of - HISTORY).date(),
               MacroObservation.series_id.in_(SERIES))
        .order_by(MacroObservation.available_at)
    )
    if not include_synthetic:
        query = query.where(MacroObservation.source.not_in(synthetic_sources))
    groups: dict[tuple[str, str], dict[date, Decimal]] = defaultdict(dict)
    for row in session.scalars(query):
        groups[(row.series_id, row.source)][row.day] = row.value  # 나중에 나온 값이 앞의 값을 덮는다
    order = list(SERIES)
    return [summarize(series_id, source, values, source in synthetic_sources)
            for (series_id, source), values in sorted(groups.items(), key=lambda g: (order.index(g[0][0]), g[0][1]))]
