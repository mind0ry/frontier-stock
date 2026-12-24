"""뉴스·공시 수집: 종목 연결 → 중복 제거 → 같은 사건 묶음 → 관심 종목의 새 사건만 이벤트로 발행 → 조회.

종목 마스터에 연결되지 않는 글은 저장하지 않는다. 이벤트는 관심 종목의 새 사건(공시는 중요 분류만)에 한 번만 만들고,
과거 자료를 한꺼번에 받을 때 업무가 쏟아지지 않도록 최근에 알게 된 것만 발행한다.
"""

import logging
import uuid
from collections.abc import Sequence
from datetime import date, datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select, union
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from frontier_analytics.collectors.batch import finish_run, start_run
from frontier_analytics.collectors.models import IngestionRun
from frontier_analytics.errors import DomainError
from frontier_analytics.events.detector import DetectedEvent
from frontier_analytics.events.service import record_events
from frontier_analytics.instruments.models import Instrument
from frontier_analytics.news_intelligence.models import NewsItem, NewsItemInstrument
from frontier_analytics.news_intelligence.rules import capital_detail, disclosure_category, find_instruments, same_story
from frontier_analytics.normalization.news import NewsRecord
from frontier_analytics.paper_trading.models import PaperAccount, PaperOrder, PaperPosition
from frontier_analytics.providers.base import NewsProvider, ProviderError
from frontier_analytics.providers.opendart import MARKETS, SOURCE as OPENDART

logger = logging.getLogger(__name__)

KST = ZoneInfo("Asia/Seoul")
# 같은 사건으로 묶을 수 있는 발표 시각 차이. 정정 공시는 늦게 나오므로 더 길게 본다.
CASE_WINDOW = {"news": timedelta(days=3), "disclosure": timedelta(days=90)}
EVENT_MAX_AGE = timedelta(days=3)


def link(record: NewsRecord, listings: dict[tuple[str, str], str], names: Sequence[tuple[str, str]]) -> list[str]:
    if record.listing is not None:
        instrument_id = listings.get(record.listing)
        return [instrument_id] if instrument_id else []
    return find_instruments(record.title, names)


def is_event(record: NewsRecord, category: str | None, new_case: bool, now: datetime) -> bool:
    return (
        new_case and now - record.published_at <= EVENT_MAX_AGE + timedelta(days=record.date_only)
        and (record.kind == "news" or category is not None)
    )


def _find_case(session: Session, record: NewsRecord, instrument_ids: list[str], synthetic: bool) -> uuid.UUID | None:
    window = CASE_WINDOW[record.kind]
    rows = session.execute(
        select(NewsItem.case_id, NewsItem.title)
        .join(NewsItemInstrument, NewsItemInstrument.item_id == NewsItem.id)
        .where(
            NewsItemInstrument.instrument_id.in_(instrument_ids), NewsItem.kind == record.kind,
            NewsItem.synthetic.is_(synthetic),
            NewsItem.published_at >= record.published_at - window, NewsItem.published_at <= record.published_at + window,
        )
        .order_by(NewsItem.published_at.desc(), NewsItem.id)
    )
    return next((case_id for case_id, title in rows if same_story(record.kind, record.title, title)), None)


def _store(
    session: Session, record: NewsRecord, instrument_ids: list[str], synthetic: bool
) -> tuple[uuid.UUID, str | None, bool] | None:
    """반환: (id, 분류, 새 사건 여부). 이미 있는 글이면 None."""
    item_id = uuid.uuid4()
    case_id = _find_case(session, record, instrument_ids, synthetic)
    category = record.category or (disclosure_category(record.title) if record.kind == "disclosure" else None)
    inserted = session.execute(
        insert(NewsItem)
        .values(
            id=item_id, kind=record.kind, source=record.source, external_id=record.external_id, title=record.title,
            url=record.url, publisher=record.publisher, category=category, case_id=case_id or item_id,
            published_at=record.published_at, date_only=record.date_only, available_at=record.available_at,
            observed_at=record.observed_at, synthetic=synthetic,
        )
        .on_conflict_do_nothing(constraint="uq_news_items_source_external")
        .returning(NewsItem.id)
    ).scalar()
    if inserted is None:
        return None
    session.execute(insert(NewsItemInstrument).values([{"item_id": item_id, "instrument_id": i} for i in instrument_ids]))
    return item_id, category, case_id is None


def ingest_news(
    session: Session, provider: NewsProvider, watch: Sequence[str], lookback_days: int, now: datetime | None = None,
    *, start: date | None = None, end: date | None = None, publish_events: bool = True,
) -> IngestionRun:
    """watch는 이벤트를 만들 관심 종목. 저장은 종목 마스터에 있는 모든 종목을 대상으로 한다."""
    now = now or datetime.now(timezone.utc)
    today = now.astimezone(KST).date()
    historical = start is not None or end is not None
    if historical:
        if provider.info.source != OPENDART or start is None or end is None or not start <= end < today:
            raise DomainError("historical news requires OpenDART and a completed start..end date range (KST)")
        if (end - start).days >= 366:
            raise DomainError("historical news date range must be at most 366 days")
    else:
        start, end = today - timedelta(days=lookback_days), today
    params = {"watch": list(watch), "start": start.isoformat(), "end": end.isoformat()}
    if not publish_events:
        params["publish_events"] = False
    run = start_run(session, provider, "news", params)
    synthetic = provider.info.synthetic
    try:
        records = provider.fetch_news(start, end, watch)
        instruments = select(Instrument.exchange, Instrument.symbol, Instrument.name, Instrument.instrument_id, Instrument.asset_type)
        if not historical:
            instruments = instruments.where(Instrument.is_active.is_(True))
        rows = session.execute(instruments).all()
        listings = {(r.exchange, r.symbol): r.instrument_id for r in rows}
        # 미국 종목의 한글명은 일반 단어와 겹치는 것이 많아 관심 종목만 제목으로 찾는다
        names = [(r.name, r.instrument_id) for r in rows
                 if r.asset_type == "stock" and (r.exchange in ("XKRX", "XKOS") or r.instrument_id in watch)]
        events: list[DetectedEvent] = []
        for record in sorted(records, key=lambda r: (r.published_at, r.external_id)):
            instrument_ids = link(record, listings, names)
            if not instrument_ids:
                run.rows_rejected += 1
                continue
            stored = _store(session, record, instrument_ids, synthetic)
            if stored is None:
                continue
            run.rows_stored += 1
            item_id, category, new_case = stored
            if publish_events and not historical and is_event(record, category, new_case, now):
                events += [
                    DetectedEvent(
                        type=record.kind, instrument_id=i, trade_date=record.published_at.astimezone(KST).date(),
                        occurred_at=record.published_at, available_at=record.available_at, data_source=record.source,
                        payload={"item_id": str(item_id), "title": record.title, "url": record.url,
                                 "publisher": record.publisher, "category": category, "date_only": record.date_only},
                        dedupe_key=str(item_id),
                    )
                    for i in instrument_ids if i in watch
                ]
        run.rows_received = len(records)
        run.events_detected = record_events(
            session, events, (provider.info.source,) if synthetic else (), trace_id=str(run.id))
        warnings = getattr(provider, "warnings", [])
        run.issues = [{"severity": "warning", "code": "provider_warning", "message": w} for w in warnings]
        coverage_end = min(end, today - timedelta(days=1))
        if provider.info.source == OPENDART and not synthetic and not warnings and start <= coverage_end:
            run.params = {**run.params, "disclosure_coverage": {
                "start": start.isoformat(), "end": coverage_end.isoformat(),
                "instrument_ids": sorted(r.instrument_id for r in rows
                                         if r.exchange in MARKETS.values() and r.asset_type == "stock"),
            }}
        return finish_run(session, run, "partial" if warnings else "succeeded")
    except ProviderError as exc:
        session.rollback()
        return finish_run(session, run, "failed", str(exc))
    except Exception as exc:
        session.rollback()
        logger.exception("news ingestion failed")
        return finish_run(session, run, "failed", type(exc).__name__)


def list_news(
    session: Session, instrument_id: str | None, kind: str | None, as_of: datetime | None, include_synthetic: bool,
    limit: int, offset: int = 0, held: bool = False,
) -> list[dict[str, Any]]:
    """최신순. as_of를 주면 그 시각까지 알 수 있었던 글만."""
    query = select(NewsItem).order_by(NewsItem.published_at.desc(), NewsItem.id).limit(limit).offset(offset)
    if instrument_id:
        query = query.join(NewsItemInstrument).where(NewsItemInstrument.instrument_id == instrument_id)
    if held:
        # 모의 계좌(과거 재생 제외)가 보유했거나 매수를 기다리는 종목의 글만
        normal = select(PaperAccount.id).where(PaperAccount.replay_clock.is_(None))
        stocks = union(
            select(PaperPosition.instrument_id).where(PaperPosition.quantity > 0, PaperPosition.account_id.in_(normal)),
            select(PaperOrder.instrument_id).where(PaperOrder.status == "pending", PaperOrder.side == "buy",
                                                   PaperOrder.account_id.in_(normal)))
        query = query.where(NewsItem.id.in_(select(NewsItemInstrument.item_id).where(NewsItemInstrument.instrument_id.in_(stocks))))
    if kind:
        query = query.where(NewsItem.kind == kind)
    if as_of:
        query = query.where(NewsItem.available_at <= as_of)
    if not include_synthetic:
        query = query.where(NewsItem.synthetic.is_(False))
    items = session.scalars(query).all()
    linked: dict[uuid.UUID, list[str]] = {i.id: [] for i in items}
    for row in session.scalars(
        select(NewsItemInstrument).where(NewsItemInstrument.item_id.in_(linked)).order_by(NewsItemInstrument.instrument_id)
    ):
        linked[row.item_id].append(row.instrument_id)
    columns = [c.key for c in NewsItem.__table__.columns]
    return [{**{c: getattr(i, c) for c in columns}, "instrument_ids": linked[i.id],
             "category_detail": capital_detail(i.title) if i.kind == "disclosure" and i.category in ("capital", None) else None}
            for i in items]
