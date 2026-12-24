"""조건별 모의 매매 연구 실행: DB의 전 종목 일봉과 공시를 행렬로 읽어 계산하고 결과를 저장한다."""

import uuid
from datetime import date, datetime, time, timezone
from typing import Any
from zoneinfo import ZoneInfo

import numpy as np
from sqlalchemy import Float, cast, select
from sqlalchemy.orm import Session

from frontier_analytics.backtest.engine import CostModel
from frontier_analytics.errors import DomainError, NotFound
from frontier_analytics.instruments.models import Instrument
from frontier_analytics.news_intelligence.models import NewsItem, NewsItemInstrument
from frontier_analytics.news_intelligence.rules import capital_detail
from frontier_analytics.pattern_research.engine import SIGNAL_LAG, SIGNALS, WARMUP, Panel, lag, price_signals, study, universe
from frontier_analytics.pattern_research.models import PatternStudy
from frontier_analytics.storage.adjustments import PriceAdjustment
from frontier_analytics.storage.market_data import DailyBarRecord

KST = ZoneInfo("Asia/Seoul")
OPEN = time(9, 0)
MIN_DAYS = 2 * WARMUP
GROUPS = {"all": "전체", "large": "거래대금 상위 200종목", "small": "거래대금 상위 200종목을 뺀 나머지"}
DISCLOSURES = {
    "paid_capital_increase": "유상증자", "bonus_issue": "무상증자", "capital_reduction": "감자",
    "treasury_share_acquisition": "자기주식 취득", "treasury_share_disposal": "자기주식 처분",
    "treasury_share_retirement": "자기주식 소각", "equity_linked_debt": "전환사채 등 주식연계채권",
    "contract": "공급계약", "dividend": "배당", "earnings": "실적", "structure": "합병·분할·지분 변동", "risk": "위험(횡령·관리종목 등)",
    "legal": "소송", "inquiry": "조회공시·풍문",
}


def _universe_ids(session: Session, source: str) -> list[str]:
    """보통주만. 우선주(코드 끝자리가 0이 아님)와 스팩은 움직임이 달라 뺀다."""
    return list(session.scalars(select(Instrument.instrument_id).where(
        Instrument.asset_type == "stock", Instrument.exchange.in_(("XKRX", "XKOS")), Instrument.symbol.endswith("0"),
        ~Instrument.name.contains("스팩"),
        select(DailyBarRecord.id).where(DailyBarRecord.instrument_id == Instrument.instrument_id,
                                        DailyBarRecord.source == source).exists()).order_by(Instrument.instrument_id)))


def load_panel(session: Session, source: str, *, start: date | None = None, as_of: datetime | None = None,
               min_days: int = MIN_DAYS) -> tuple[list[date], list[str], Panel]:
    """start부터, as_of까지 공개된 일봉만 읽는다 (없으면 전체)."""
    table = DailyBarRecord
    known = [table.source == source, table.adjusted.is_(False)]
    if start:
        known.append(table.trade_date >= start)
    if as_of:
        known += [table.available_at <= as_of, table.trade_date <= as_of.astimezone(KST).date()]
    ids = _universe_ids(session, source)
    days = list(session.scalars(select(table.trade_date).where(*known).distinct().order_by(table.trade_date)))
    if not ids or len(days) < min_days:
        raise DomainError(f"needs at least {min_days} trading days of {source} stock prices (found {len(days)})")
    row, column = {d: i for i, d in enumerate(days)}, {i: n for n, i in enumerate(ids)}
    shape = (len(days), len(ids))
    prices = [np.full(shape, np.nan) for _ in range(4)]
    volume = np.zeros(shape)
    query = select(table.instrument_id, table.trade_date, *(cast(c, Float) for c in (table.open, table.high, table.low, table.close)),
                   table.volume).where(*known).execution_options(yield_per=20000)
    for part in session.execute(query).partitions():
        kept = [r for r in part if r[0] in column]
        if not kept:
            continue
        at = ([row[r[1]] for r in kept], [column[r[0]] for r in kept])
        for n, target in enumerate(prices):
            target[at] = [r[2 + n] for r in kept]
        volume[at] = [r[6] for r in kept]
    for item in session.scalars(select(PriceAdjustment).where(PriceAdjustment.source == source, PriceAdjustment.ex_date <= days[-1])):
        if item.instrument_id in column:
            before, n = np.searchsorted(np.array(days, "datetime64[D]"), np.datetime64(item.ex_date)), column[item.instrument_id]
            for target in prices:
                target[:before, n] *= float(item.ratio)
            volume[:before, n] /= float(item.ratio)
    return days, ids, Panel(*prices, volume)


def disclosure_signals(session: Session, days: list[date], ids: list[str], synthetic: bool,
                       as_of: datetime | None = None) -> dict[str, np.ndarray]:
    """중요 공시의 원공시가 공개된 뒤 처음 열리는 장."""
    column = {i: n for n, i in enumerate(ids)}
    opens = np.array([datetime.combine(d, OPEN, KST).timestamp() for d in days])
    found: dict[str, np.ndarray] = {}
    query = (select(NewsItemInstrument.instrument_id, NewsItem.available_at, NewsItem.category, NewsItem.title)
             .join(NewsItem).where(NewsItem.kind == "disclosure", NewsItem.category.is_not(None),
                                   NewsItem.case_id == NewsItem.id, NewsItem.synthetic.is_(synthetic),
                                   NewsItem.available_at >= datetime.combine(days[0], time.min, KST)))
    if as_of:
        query = query.where(NewsItem.available_at <= as_of)
    for instrument_id, available_at, category, title in session.execute(query):
        key = capital_detail(title) if category == "capital" else category
        day = int(np.searchsorted(opens, available_at.timestamp(), side="right"))
        if key in DISCLOSURES and instrument_id in column and 0 < day < len(days):
            found.setdefault(f"disclosure:{key}", np.zeros((len(days), len(ids)), bool))[day, column[instrument_id]] = True
    return found


def describe(result: dict[str, Any]) -> str:
    """확인된 규칙을 사람이 읽는 문장으로."""
    signal = result["signal"]
    subject = SIGNALS.get(signal) or f"{DISCLOSURES[signal.partition(':')[2]]} 공시가 나온 종목"
    after = result["holdout"]
    text = (f"국내 주식({GROUPS[result['group']]})에서 {subject}은 이후 {result['horizon']}거래일 동안 같은 날 살 수 있었던 종목 평균보다 "
            f"평균 {abs(after['mean']) * 100:.2f}%p {'더 올랐다' if after['mean'] > 0 else '덜 올랐다'}.")
    if result["net_return"] is not None:
        text += f" 매매 비용을 빼면 {result['net_return'] * 100:+.2f}%p다."
    return text


def run_study(session: Session, study_id: uuid.UUID, source: str, horizons: list[int], split_date: date | None,
              costs: CostModel, synthetic: bool) -> PatternStudy:
    if existing := session.get(PatternStudy, study_id):
        return existing
    days, ids, panel = load_panel(session, source)
    split = int(np.searchsorted(np.array(days, "datetime64[D]"), np.datetime64(split_date))) if split_date else int(len(days) * 0.6)
    if not WARMUP <= split <= len(days) - 60:
        raise DomainError("split_date must leave at least 250 trading days before and 60 after")
    eligible, large = universe(panel)
    # 장 마감 자료로 만든 신호를 실제로 살 수 있는 날로 옮긴다
    signals = {key: lag(value, SIGNAL_LAG) for key, value in price_signals(panel, eligible).items()}
    signals |= disclosure_signals(session, days, ids, synthetic)
    cost = float(costs.rate(2 * costs.commission_bps + 2 * costs.slippage_bps + costs.sell_tax_bps))
    results = study(panel, signals, lag(eligible, SIGNAL_LAG), lag(large, SIGNAL_LAG), sorted(set(horizons)), split, cost)
    for item in results:
        if item["status"] == "confirmed":
            item["statement"] = describe(item)
    count = {s: sum(r["status"] == s for r in results) for s in ("confirmed", "inconclusive", "refuted", "no_effect", "insufficient")}
    record = PatternStudy(
        id=study_id, data_source=source, synthetic=synthetic,
        params={"horizons": sorted(set(horizons)), "split_date": split_date.isoformat() if split_date else None},
        summary={"start": days[0].isoformat(), "end": days[-1].isoformat(), "split_date": days[split].isoformat(),
                 "days": len(days), "instruments": len(ids), "round_trip_cost": cost, "counts": count,
                 "simulated_trades": sum((r["discovery"] or {}).get("events", 0) + (r["holdout"] or {}).get("events", 0) for r in results)},
        results=results, created_at=datetime.now(timezone.utc))
    session.add(record)
    session.commit()
    return record


def get_study(session: Session, study_id: uuid.UUID) -> PatternStudy:
    if (record := session.get(PatternStudy, study_id)) is None:
        raise NotFound(f"pattern study {study_id} not found")
    return record


def list_studies(session: Session, limit: int) -> list[PatternStudy]:
    return list(session.scalars(select(PatternStudy).order_by(PatternStudy.created_at.desc()).limit(limit)))
