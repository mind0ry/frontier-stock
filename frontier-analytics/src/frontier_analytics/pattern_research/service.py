"""조건별 모의 매매 연구 실행: DB의 전 종목 일봉, 공시, 재무 보고서를 행렬로 읽어 계산하고 결과를 저장한다."""

import uuid
from datetime import date, datetime, time, timezone
from typing import Any
from zoneinfo import ZoneInfo

import numpy as np
from sqlalchemy import Float, cast, select
from sqlalchemy.orm import Session

from frontier_analytics.backtest.engine import CostModel
from frontier_analytics.backtest.ticks import slippage_rates
from decimal import Decimal, InvalidOperation

from frontier_analytics.errors import DomainError, NotFound
from frontier_analytics.fundamentals.models import FinancialReportRecord
from frontier_analytics.instruments.models import Instrument
from frontier_analytics.news_intelligence.models import NewsItem, NewsItemInstrument
from frontier_analytics.news_intelligence.rules import capital_detail
from frontier_analytics.pattern_research.engine import SIGNAL_LAG, SIGNALS, WARMUP, Panel, lag, price_signals, study, universe
from frontier_analytics.pattern_research.models import PatternStudy
from frontier_analytics.pattern_research.valuation import VALUATIONS, valuation_signals
from frontier_analytics.storage.adjustments import PriceAdjustment
from frontier_analytics.storage.market_data import DailyBarRecord

KST = ZoneInfo("Asia/Seoul")
OPEN = time(9, 0)
MIN_DAYS = 2 * WARMUP
PAPER_SLIPPAGE_BPS = CostModel().slippage_bps
GROUPS = {"all": "전체", "large": "거래대금 상위 200종목", "small": "거래대금 상위 200종목을 뺀 나머지"}
DISCLOSURES = {
    "paid_capital_increase": "유상증자", "bonus_issue": "무상증자", "capital_reduction": "감자",
    "treasury_share_acquisition": "자기주식 취득", "treasury_share_disposal": "자기주식 처분",
    "treasury_share_retirement": "자기주식 소각", "equity_linked_debt": "전환사채 등 주식연계채권",
    "contract": "공급계약", "dividend": "배당", "earnings": "실적", "structure": "합병·분할·지분 변동", "risk": "위험(횡령·관리종목 등)",
    "legal": "소송", "inquiry": "조회공시·풍문",
}


# 재무 보고서가 처음 공개된 뒤 첫 장에 두는 신호. 같은 보고서에 적힌 전년 같은 기간과 비교한다. 기준값(30%, 20%)은 검증 전 가정이다
FINANCIALS = {
    "profit_up": "영업이익이 전년 같은 기간보다 30% 이상 늘었다고 발표한 종목",
    "profit_down": "영업이익이 전년 같은 기간보다 30% 이상 줄었다고 발표한 종목",
    "turn_profit": "영업손익이 적자에서 흑자로 바뀌었다고 발표한 종목",
    "turn_loss": "영업손익이 흑자에서 적자로 바뀌었다고 발표한 종목",
    "sales_up": "매출이 전년 같은 기간보다 20% 이상 늘었다고 발표한 종목",
    "sales_down": "매출이 전년 같은 기간보다 20% 이상 줄었다고 발표한 종목",
}
PROFIT_CHANGE, SALES_CHANGE = Decimal("0.3"), Decimal("0.2")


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
    # 호가 단위는 그날 실제로 거래된 가격에 적용되므로 분할을 반영하기 전에 계산한다
    slippage = slippage_rates(prices[0], float(CostModel.rate(PAPER_SLIPPAGE_BPS)))
    for item in session.scalars(select(PriceAdjustment).where(PriceAdjustment.source == source, PriceAdjustment.ex_date <= days[-1])):
        if item.instrument_id in column:
            before, n = np.searchsorted(np.array(days, "datetime64[D]"), np.datetime64(item.ex_date)), column[item.instrument_id]
            for target in prices:
                target[:before, n] *= float(item.ratio)
            volume[:before, n] /= float(item.ratio)
    return days, ids, Panel(*prices, volume, slippage)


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


def _amount(values: dict[str, Any], account: str) -> Decimal | None:
    try:
        value = Decimal(values[account])
    except (KeyError, TypeError, InvalidOperation):
        return None
    return value if value.is_finite() else None


def financial_kinds(values: dict[str, Any], prior: dict[str, Any]) -> list[str]:
    """보고서 한 건이 해당하는 재무 신호. 전년 값이 없으면 판단하지 않는다."""
    found = []
    profit, before = _amount(values, "operating_income"), _amount(prior, "operating_income")
    if profit is not None and before is not None:
        if before > 0:
            found += ["turn_loss"] if profit <= 0 else (["profit_up"] if profit >= before * (1 + PROFIT_CHANGE) else
                                                        ["profit_down"] if profit <= before * (1 - PROFIT_CHANGE) else [])
        elif profit > 0:
            found.append("turn_profit")
    sales, before = _amount(values, "revenue"), _amount(prior, "revenue")
    if sales is not None and before is not None and before > 0:
        found += ["sales_up"] if sales >= before * (1 + SALES_CHANGE) else ["sales_down"] if sales <= before * (1 - SALES_CHANGE) else []
    return found


def financial_signals(session: Session, days: list[date], ids: list[str], synthetic_sources: tuple[str, ...], synthetic: bool,
                      as_of: datetime | None = None) -> dict[str, np.ndarray]:
    """재무 보고서가 처음 공개된 뒤 처음 열리는 장. 같은 결산기의 정정 보고서는 쓰지 않는다(가장 먼저 공개된 것만)."""
    column = {i: n for n, i in enumerate(ids)}
    opens = np.array([datetime.combine(d, OPEN, KST).timestamp() for d in days])
    table = FinancialReportRecord
    query = (select(table.instrument_id, table.period_end, table.months, table.available_at, table.values, table.prior)
             .where(table.source.in_(synthetic_sources) if synthetic else table.source.not_in(synthetic_sources),
                    table.available_at >= datetime.combine(days[0], time.min, KST))
             .order_by(table.available_at, table.report_id))
    if as_of:
        query = query.where(table.available_at <= as_of)
    found: dict[str, np.ndarray] = {}
    seen: set[tuple[str, date, int]] = set()
    for instrument_id, period_end, months, available_at, values, prior in session.execute(query):
        if instrument_id not in column or (instrument_id, period_end, months) in seen:
            continue
        seen.add((instrument_id, period_end, months))
        day = int(np.searchsorted(opens, available_at.timestamp(), side="right"))
        if 0 < day < len(days):
            for kind in financial_kinds(values, prior or {}):
                found.setdefault(f"financial:{kind}", np.zeros((len(days), len(ids)), bool))[day, column[instrument_id]] = True
    return found


def signal_label(signal: str) -> str:
    """조건 이름을 사람이 읽는 말로. 모르는 조건은 이름 그대로 둔다."""
    kind, _, name = signal.partition(":")
    named = {"financial": FINANCIALS, "valuation": VALUATIONS}.get(kind, {}).get(name)
    return SIGNALS.get(signal) or named or (f"{DISCLOSURES[name]} 공시가 나온 종목" if name in DISCLOSURES else signal)


def describe(result: dict[str, Any]) -> str:
    """확인된 규칙을 사람이 읽는 문장으로."""
    subject = signal_label(result["signal"])
    after = result["holdout"]
    text = (f"국내 주식({GROUPS[result['group']]})에서 {subject}은 이후 {result['horizon']}거래일 동안 같은 날 살 수 있었던 종목 평균보다 "
            f"평균 {abs(after['mean']) * 100:.2f}%p {'더 올랐다' if after['mean'] > 0 else '덜 올랐다'}.")
    if result["net_return"] is not None:
        text += f" 매매 비용을 빼면 {result['net_return'] * 100:+.2f}%p다."
    return text


def run_study(session: Session, study_id: uuid.UUID, source: str, horizons: list[int], split_date: date | None,
              costs: CostModel, synthetic: bool, synthetic_sources: tuple[str, ...] = ()) -> PatternStudy:
    if existing := session.get(PatternStudy, study_id):
        return existing
    days, ids, panel = load_panel(session, source)
    split = int(np.searchsorted(np.array(days, "datetime64[D]"), np.datetime64(split_date))) if split_date else int(len(days) * 0.6)
    if not WARMUP <= split <= len(days) - 60:
        raise DomainError("split_date must leave at least 250 trading days before and 60 after")
    eligible, large = universe(panel)
    # 장 마감 자료로 만든 신호를 실제로 살 수 있는 날로 옮긴다
    signals = {key: lag(value, SIGNAL_LAG) for key, value in price_signals(panel, eligible).items()}
    signals |= {key: lag(value, SIGNAL_LAG) for key, value in valuation_signals(
        session, source, days, ids, panel, eligible, synthetic_sources, synthetic).items()}
    signals |= disclosure_signals(session, days, ids, synthetic)
    signals |= financial_signals(session, days, ids, synthetic_sources, synthetic)
    # 체결 손실은 종목마다 다르므로(panel.slippage) 수수료와 세금만 넘긴다
    cost = float(costs.rate(2 * costs.commission_bps + costs.sell_tax_bps))
    results = study(panel, signals, lag(eligible, SIGNAL_LAG), lag(large, SIGNAL_LAG), sorted(set(horizons)), split, cost,
                    np.array([d.year for d in days]))
    for item in results:
        if item["status"] == "confirmed":
            item["statement"] = describe(item)
    # 화면에 보여 줄 대표 비용: 가운데 종목의 왕복 비용
    typical = cost + 2 * float(np.nanmedian(np.where(eligible, panel.slippage, np.nan)))
    count = {s: sum(r["status"] == s for r in results) for s in ("confirmed", "inconclusive", "refuted", "no_effect", "insufficient")}
    record = PatternStudy(
        id=study_id, data_source=source, synthetic=synthetic,
        params={"horizons": sorted(set(horizons)), "split_date": split_date.isoformat() if split_date else None},
        summary={"start": days[0].isoformat(), "end": days[-1].isoformat(), "split_date": days[split].isoformat(),
                 "days": len(days), "instruments": len(ids), "round_trip_cost": typical, "counts": count,
                 # 비용을 빼고도 남는 사는 조건과, 피할 조건의 수
                 "buy": sum(r["status"] == "confirmed" and (r["net_return"] or 0) > 0 for r in results),
                 "avoid": sum(r["status"] == "confirmed" and r["direction"] == "down" for r in results),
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
