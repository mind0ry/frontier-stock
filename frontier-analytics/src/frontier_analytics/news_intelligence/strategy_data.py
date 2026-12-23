"""공시 전략용 원결정 시각과 OpenDART 수집 범위를 조회한다. 신호와 수집 범위 경고에 같은 자료를 쓴다."""

import uuid
from bisect import bisect_left
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from frontier_analytics.collectors.models import IngestionRun
from frontier_analytics.errors import DomainError
from frontier_analytics.instruments.models import Instrument
from frontier_analytics.news_intelligence.models import NewsItem, NewsItemInstrument
from frontier_analytics.news_intelligence.rules import is_paid_capital_decision
from frontier_analytics.providers.opendart import MARKETS, SOURCE
from frontier_analytics.strategy_engine.base import DISCLOSURE_TZ, Bar, CapitalRaisePause, Strategy


def require_disclosure_market(instrument: Instrument) -> None:
    if instrument.exchange not in MARKETS.values() or instrument.asset_type != "stock":
        raise DomainError("capital_raise_pause requires XKRX or XKOS stocks")


@dataclass(frozen=True)
class StrategyDisclosures:
    available_at: tuple[datetime, ...] = ()
    warnings: tuple[dict[str, Any], ...] = ()


def _missing_dates(session: Session, instrument_id: str, start: date, end: date, synthetic: bool) -> list[date]:
    days = {start + timedelta(days=offset) for offset in range((end - start).days + 1)}
    if not synthetic:
        coverage = IngestionRun.params["disclosure_coverage"]
        ranges = session.scalars(select(coverage).where(
            IngestionRun.provider == SOURCE, IngestionRun.dataset == "news", IngestionRun.status == "succeeded",
            coverage["instrument_ids"].contains([instrument_id]),
            coverage["start"].as_string() <= end.isoformat(), coverage["end"].as_string() >= start.isoformat(),
        ))
        for interval in ranges:
            first = max(start, date.fromisoformat(interval["start"]))
            last = min(end, date.fromisoformat(interval["end"]))
            days.difference_update(first + timedelta(days=offset) for offset in range((last - first).days + 1))
    return sorted(days)


def load_strategy_disclosures(
    session: Session, instrument: Instrument, bars: Sequence[Bar], strategy: Strategy,
    price_source: str, synthetic: bool,
) -> StrategyDisclosures:
    if not isinstance(strategy, CapitalRaisePause):
        return StrategyDisclosures()
    require_disclosure_market(instrument)
    if not bars:
        return StrategyDisclosures()
    dates = [date.fromisoformat(bar.trade_date) for bar in bars]
    pause = timedelta(days=strategy.pause_days)
    first_day = min(dates) - pause
    previous_day = timedelta(days=1)
    # 과거 날짜로만 접수된 공시는 자정부터 알 수 있으므로, 신호일 전날까지의 접수 자료를 확인한다.
    missing = _missing_dates(session, instrument.instrument_id, first_day, max(dates) - previous_day, synthetic)
    uncovered = []
    for day in dates:
        ix = bisect_left(missing, day - pause)
        if ix < len(missing) and missing[ix] < day:
            uncovered.append(day)
    warnings = ({"code": "missing_disclosure_coverage", "instrument_id": instrument.instrument_id,
                 "first_trade_date": uncovered[0].isoformat(), "uncovered_signals": len(uncovered)},) if uncovered else ()

    first_signal = datetime.combine(first_day + previous_day, time.min, DISCLOSURE_TZ)
    latest_signal = max(bar.available_at for bar in bars if bar.available_at is not None)
    rows = session.execute(
        select(NewsItem.case_id, NewsItem.title, NewsItem.available_at).join(NewsItemInstrument).where(
            NewsItemInstrument.instrument_id == instrument.instrument_id, NewsItem.kind == "disclosure",
            NewsItem.synthetic.is_(synthetic), NewsItem.source == (price_source if synthetic else SOURCE),
            NewsItem.title.contains("증자"), NewsItem.available_at <= latest_signal,
        ).order_by(NewsItem.available_at, NewsItem.id)
    )
    cases: dict[uuid.UUID, datetime] = {}
    for case_id, title, available_at in rows:
        if is_paid_capital_decision(title):
            cases.setdefault(case_id, available_at)
    return StrategyDisclosures(tuple(at for at in cases.values() if at >= first_signal), warnings)
