"""전 종목 일봉 수집: 마지막으로 저장한 날 다음부터 하루씩 이어 받는다. 하루가 한 트랜잭션이라 중간에 멈춰도 이어진다.

분할·권리락은 직전 저장 종가와 거래소 기준가격을 비교해 찾으므로 날짜 순서대로만 저장한다(시작일을 되돌릴 수 없다).
전 종목이라 시장 이벤트는 만들지 않는다. 분석 업무가 하루 수백 건씩 쏟아지는 것을 막기 위해서다.
"""

import logging
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from frontier_analytics.collectors.batch import MAX_RECORDED_ISSUES, finish_run, start_run
from frontier_analytics.collectors.models import IngestionRun
from frontier_analytics.data_quality.bars import check_bar
from frontier_analytics.instruments.calendar import is_session
from frontier_analytics.instruments.models import Instrument
from frontier_analytics.normalization.bars import DailyBar
from frontier_analytics.providers.base import ProviderError
from frontier_analytics.providers.data_go_kr import FIRST_DAY, SOURCE, DataGoKrProvider, MarketRow
from frontier_analytics.storage.adjustments import Adjustment, snap
from frontier_analytics.storage.adjustments import store as store_adjustments
from frontier_analytics.storage.listed_shares import known_shares, store_changes
from frontier_analytics.storage.market_data import DailyBarRecord, upsert_bars

logger = logging.getLogger(__name__)
KST = ZoneInfo("Asia/Seoul")
PUBLISHED_AT = time(13, 0)
# 거래일인데 자료가 없을 때: 최근이면 아직 안 나온 것으로 보고 멈추고, 오래됐으면 임시 휴장으로 보고 넘어간다
LATE = timedelta(days=7)
# ETF는 분배락도 기준가격에 반영된다. 분배금은 수량을 바꾸는 조정이 아니므로 큰 변화(분할·병합)만 조정으로 본다
ETF_MIN_CHANGE = Decimal("0.1")
# 기준가격은 호가 단위(최대 0.5%)로 반올림돼 있다. 이 안에 정수 배가 있으면 액면분할·병합으로 본다 (카카오 5:1: 558,000 → 112,000)
TICK_ERROR = Decimal("0.005")
KR = ("XKRX", "XKOS")


def published_at(day: date) -> datetime:
    """기준일 다음 거래일 13시. 그 전에는 이 값을 알 수 없었던 것으로 본다."""
    following = day + timedelta(days=1)
    while not is_session("XKRX", following):
        following += timedelta(days=1)
    return datetime.combine(following, PUBLISHED_AT, KST).astimezone(timezone.utc)


def adjustment(row: MarketRow, previous: Decimal | None, day: date) -> Adjustment | None:
    if previous is None or row.base_price <= 0 or row.base_price == previous:
        return None
    ratio = row.base_price / previous
    if row.asset_type == "etf" and abs(ratio - 1) < ETF_MIN_CHANGE:
        return None
    return Adjustment(day, snap(ratio, TICK_ERROR), 1 / min(row.base_price, previous))


def _store_instruments(session: Session, rows: list[MarketRow]) -> None:
    """처음 보는 종목은 비활성으로 넣고, 최신 날짜까지 따라잡았을 때 상장 여부를 정한다. 기존 종목은 이름만 바꾼다."""
    stmt = insert(Instrument).values([
        {"instrument_id": r.instrument_id, "exchange": r.exchange, "symbol": r.symbol, "name": r.name, "currency": "KRW",
         "asset_type": r.asset_type, "is_active": False, "external_ids": {}, "source": SOURCE} for r in rows])
    session.execute(stmt.on_conflict_do_update(
        index_elements=["instrument_id"], set_={"name": stmt.excluded.name, "updated_at": func.now()},
        where=Instrument.name != stmt.excluded.name))


def _shares(rows: list[MarketRow]) -> dict[str, int]:
    return {r.instrument_id: r.listed_shares for r in rows if r.listed_shares}


def _store_day(session: Session, day: date, rows: list[MarketRow], last_close: dict[str, Decimal], shares: dict[str, int], now: datetime,
               run: IngestionRun) -> list[dict]:
    _store_instruments(session, rows)
    available = min(published_at(day), now)
    store_changes(session, SOURCE, day, _shares(rows), shares, available)
    bars, issues = [], []
    for row in rows:
        if not row.traded:
            continue
        bar = DailyBar(row.instrument_id, day, row.open, row.high, row.low, row.close, row.volume, "KRW", False, SOURCE,
                       available, now)
        errors = [i for i in check_bar(bar) if i.severity == "error"]
        if errors:
            run.rows_rejected += 1
            issues += [vars(i) for i in errors]
            continue
        bars.append(bar)
        if found := adjustment(row, last_close.get(row.instrument_id), day):
            store_adjustments(session, row.instrument_id, SOURCE, [found])
        last_close[row.instrument_id] = row.close
    upsert_bars(session, bars, ingestion_run_id=str(run.id))
    run.rows_received += len(rows)
    run.rows_stored += len(bars)
    return issues


def _mark_listed(session: Session, rows: list[MarketRow]) -> None:
    listed = {r.instrument_id for r in rows}
    known = session.execute(select(Instrument.instrument_id, Instrument.is_active).where(
        Instrument.exchange.in_(KR), Instrument.asset_type.in_(("stock", "etf")))).all()
    for active in (True, False):
        changed = [i for i, now_active in known if (i in listed) is active and now_active is not active]
        if changed:
            session.execute(update(Instrument).where(Instrument.instrument_id.in_(changed)).values(is_active=active))


def ingest_market_bars(session: Session, provider: DataGoKrProvider, max_days: int, now: datetime | None = None,
                       first_day: date = FIRST_DAY) -> IngestionRun:
    now = now or datetime.now(timezone.utc)
    today = now.astimezone(KST).date()
    last = session.scalar(select(func.max(DailyBarRecord.trade_date)).where(DailyBarRecord.source == SOURCE))
    day = last + timedelta(days=1) if last else first_day
    run = start_run(session, provider, "market_bars", {"start": day.isoformat(), "max_days": max_days})
    issues: list[dict] = []
    try:
        latest = select(DailyBarRecord.instrument_id, DailyBarRecord.close).where(DailyBarRecord.source == SOURCE).distinct(
            DailyBarRecord.instrument_id).order_by(DailyBarRecord.instrument_id, DailyBarRecord.trade_date.desc())
        last_close = dict(session.execute(latest).tuples().all())
        shares = known_shares(session, SOURCE)
        rows: list[MarketRow] = []
        stored_days, waiting = 0, False
        while day < today and stored_days < max_days:
            if is_session("XKRX", day):
                if received := provider.fetch_market_day(day):
                    rows = received
                    issues += _store_day(session, day, rows, last_close, shares, now, run)
                    stored_days += 1
                    run.params = {**run.params, "end": day.isoformat(), "days": stored_days}
                    run.issues = issues[:MAX_RECORDED_ISSUES]
                    session.commit()
                elif today - day <= LATE:
                    waiting = True
                    break
                else:
                    issues.append({"severity": "warning", "code": "missing_market_day", "trade_date": day.isoformat(),
                                   "message": "no prices on an expected session"})
            day += timedelta(days=1)
        caught_up = waiting or day >= today
        if rows and caught_up:
            _mark_listed(session, rows)
        run.params = {**run.params, "caught_up": caught_up}
        run.issues = issues[:MAX_RECORDED_ISSUES]
        return finish_run(session, run, "partial" if run.rows_rejected else "succeeded")
    except ProviderError as exc:
        session.rollback()
        return finish_run(session, run, "failed", str(exc))
    except Exception as exc:
        session.rollback()
        logger.exception("market bar ingestion failed")
        return finish_run(session, run, "failed", type(exc).__name__)


def ingest_listed_shares(session: Session, provider: DataGoKrProvider, max_months: int, now: datetime | None = None) -> IngestionRun:
    """이미 받은 일봉 기간의 상장주식수를 달마다 첫 거래일 하루씩 채운다. 일봉을 다시 받지 않고 과거 시가총액을 계산하기 위한 것이다.

    끝낸 달을 실행 기록에 남겨 다음 실행이 이어 간다. 달 중간의 변화는 다음 달 첫 거래일부터 알 수 있었던 것으로 본다.
    """
    now = now or datetime.now(timezone.utc)
    first, last = session.execute(select(func.min(DailyBarRecord.trade_date), func.max(DailyBarRecord.trade_date)).where(
        DailyBarRecord.source == SOURCE)).one()
    done = session.scalar(select(IngestionRun.params["end"].astext).where(
        IngestionRun.dataset == "listed_shares", IngestionRun.provider == provider.info.name, IngestionRun.status == "succeeded",
        IngestionRun.params["end"].astext.is_not(None)).order_by(IngestionRun.params["end"].astext.desc()).limit(1))
    run = start_run(session, provider, "listed_shares", {"max_months": max_months, "caught_up": first is None})
    try:
        month = None
        if first is not None:
            month = date.fromisoformat(done).replace(day=1) + timedelta(days=32) if done else first
        months = 0
        while month is not None and months < max_months:
            day = max(month.replace(day=1), first)
            while day <= last and not session.scalar(select(DailyBarRecord.id).where(
                    DailyBarRecord.source == SOURCE, DailyBarRecord.trade_date == day).limit(1)):
                day += timedelta(days=1)
            if day > last:
                run.params = {**run.params, "caught_up": True}
                break
            if rows := provider.fetch_market_day(day):
                _store_instruments(session, rows)
                found = _shares(rows)
                run.rows_received += len(found)
                run.rows_stored += store_changes(session, SOURCE, day, found, known_shares(session, SOURCE, day),
                                                 min(published_at(day), now))
            run.params = {**run.params, "end": day.isoformat()}
            session.commit()
            months, month = months + 1, day.replace(day=1) + timedelta(days=32)
        return finish_run(session, run, "succeeded")
    except ProviderError as exc:
        session.rollback()
        return finish_run(session, run, "failed", str(exc))
    except Exception as exc:
        session.rollback()
        logger.exception("listed shares ingestion failed")
        return finish_run(session, run, "failed", type(exc).__name__)
