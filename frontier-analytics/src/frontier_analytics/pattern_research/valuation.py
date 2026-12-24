"""연구용 가치평가 신호: 전 종목의 시가총액, 순자산 대비 가격(PBR), 이익 대비 가격(PER)으로 날마다 싼 종목과 비싼 종목을 고른다.

- 주식 수는 금융위원회 시세 자료의 상장주식수다. 그 값을 본 뒤 분할·병합이 있었으면 조정 비율로 고친다.
- 순자산과 최근 12개월 순이익은 그날 장이 열리기 전까지 공개된 보고서만 쓴다. 같은 결산기의 정정 보고서는 쓰지 않는다.
- 보통주 시가총액만 센다. 우선주가 있는 회사는 실제보다 조금 싸 보인다.
- 재무가 있는 종목이 하루 MIN_COVERAGE개보다 적은 날은 "상위 10%"가 의미 없으므로 신호를 만들지 않는다.
"""

from collections import defaultdict
from datetime import date, datetime, time, timedelta
from decimal import Decimal, InvalidOperation
from math import prod
from types import SimpleNamespace
from typing import Any
from zoneinfo import ZoneInfo

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from frontier_analytics.fundamentals.models import FinancialReportRecord
from frontier_analytics.fundamentals.valuation import trailing_net_income
from frontier_analytics.pattern_research.engine import Panel, tail_masks
from frontier_analytics.storage.adjustments import PriceAdjustment
from frontier_analytics.storage.listed_shares import ListedShares

KST = ZoneInfo("Asia/Seoul")
OPEN = time(9, 0)
SHARE = 0.1
MIN_COVERAGE = 200
# 마지막 보고서의 결산일이 이보다 오래되면 쓰지 않는다
STALE_REPORT = timedelta(days=400)
VALUATIONS = {
    "book_cheap": "시가총액이 순자산에 비해 가장 싼 10%인 종목",
    "book_expensive": "시가총액이 순자산에 비해 가장 비싼 10%인 종목",
    "earnings_cheap": "시가총액이 최근 12개월 순이익에 비해 가장 싼 10%인 종목(흑자만)",
    "earnings_expensive": "시가총액이 최근 12개월 순이익에 비해 가장 비싼 10%인 종목(흑자만)",
    "loss": "최근 12개월 순이익이 적자인 종목",
    "small_cap": "시가총액이 가장 작은 10%인 종목",
    "big_cap": "시가총액이 가장 큰 10%인 종목",
}


def _steps(shape: tuple[int, int], points: list[tuple[int, int, float]]) -> np.ndarray:
    """(행, 열, 값)을 놓고 다음 값이 나올 때까지 아래로 채운다."""
    values = np.full(shape, np.nan)
    for row, column, value in points:  # 시간 순서대로 온다
        values[row:, column] = value
    return values


def market_caps(session: Session, source: str, days: list[date], ids: list[str], close: np.ndarray, as_of: datetime | None) -> np.ndarray:
    """날짜×종목 시가총액. close는 마지막 날 기준으로 분할을 반영한 종가다."""
    column = {i: n for n, i in enumerate(ids)}
    ratios: dict[str, list[tuple[date, Decimal]]] = defaultdict(list)
    for i, ex_date, ratio in session.execute(select(PriceAdjustment.instrument_id, PriceAdjustment.ex_date, PriceAdjustment.ratio).where(
            PriceAdjustment.source == source, PriceAdjustment.ex_date <= days[-1])):
        ratios[i].append((ex_date, ratio))
    query = select(ListedShares.instrument_id, ListedShares.trade_date, ListedShares.shares).where(
        ListedShares.source == source, ListedShares.trade_date <= days[-1]).order_by(ListedShares.trade_date)
    if as_of:
        query = query.where(ListedShares.available_at <= as_of)
    points, calendar = [], np.array(days, "datetime64[D]")
    for i, seen, shares in session.execute(query):
        if i in column:
            # 종가와 같은 단위(마지막 날 기준)로 맞춘 주식 수. 값을 본 뒤에 있었던 분할만 반영한다
            unit = float(prod(ratio for ex_date, ratio in ratios[i] if ex_date > seen))
            points.append((int(np.searchsorted(calendar, np.datetime64(seen))), column[i], shares / unit))
    return close * _steps(close.shape, points)


def _number(value: float | Decimal | None) -> float:
    return np.nan if value is None else float(value)


def _amount(values: dict[str, Any], account: str) -> float | None:
    try:
        value = Decimal(values[account])
    except (KeyError, TypeError, InvalidOperation):
        return None
    return float(value) if value.is_finite() else None


def fundamentals(session: Session, days: list[date], ids: list[str], synthetic_sources: tuple[str, ...], synthetic: bool,
                 as_of: datetime | None) -> tuple[np.ndarray, np.ndarray]:
    """날짜×종목 (순자산, 최근 12개월 순이익). 행 d의 값은 d일 장이 열리기 전까지 공개된 보고서로 계산한다."""
    column = {i: n for n, i in enumerate(ids)}
    opens = np.array([datetime.combine(d, OPEN, KST).timestamp() for d in days])
    calendar = np.array(days, "datetime64[D]")
    table = FinancialReportRecord
    query = (select(table.instrument_id, table.period_end, table.months, table.available_at, table.values)
             .where(table.source.in_(synthetic_sources) if synthetic else table.source.not_in(synthetic_sources), table.currency == "KRW")
             .order_by(table.available_at, table.report_id))
    if as_of:
        query = query.where(table.available_at <= as_of)
    known: dict[str, dict[tuple[date, int], SimpleNamespace]] = defaultdict(dict)
    # 종목마다 (쓰기 시작하는 행, 오래돼서 그만 쓰는 행, 순자산, 순이익)
    reports_of: dict[int, list[tuple[int, int, float, float]]] = defaultdict(list)
    for i, period_end, months, available_at, values in session.execute(query):
        if i not in column or (period_end, months) in known[i]:
            continue
        known[i][period_end, months] = SimpleNamespace(period_end=period_end, months=months, values=values)
        reports = sorted(known[i].values(), key=lambda r: (r.period_end, r.months), reverse=True)
        if reports[0].period_end != period_end:
            continue  # 늦게 들어온 옛 보고서로 최신 값을 덮지 않는다
        reports_of[column[i]].append((
            int(np.searchsorted(opens, available_at.timestamp(), side="right")),
            int(np.searchsorted(calendar, np.datetime64(period_end + STALE_REPORT))),
            _number(_amount(values, "equity")), _number(trailing_net_income(reports))))
    equity, income = np.full((len(days), len(ids)), np.nan), np.full((len(days), len(ids)), np.nan)
    for n, items in reports_of.items():
        for (start, stale, book, profit), following in zip(items, [*(item[0] for item in items[1:]), len(days)]):
            equity[start:min(following, stale), n], income[start:min(following, stale), n] = book, profit
    return equity, income


def valuation_signals(session: Session, source: str, days: list[date], ids: list[str], panel: Panel, eligible: np.ndarray,
                      synthetic_sources: tuple[str, ...], synthetic: bool, as_of: datetime | None = None) -> dict[str, np.ndarray]:
    """그날 장 마감까지의 자료로 정한 신호. 이름은 'valuation:<조건>'이다. 자료가 모자란 조건은 넣지 않는다."""
    cap = market_caps(session, source, days, ids, panel.close, as_of)
    equity, income = fundamentals(session, days, ids, synthetic_sources, synthetic, as_of)
    found: dict[str, np.ndarray] = {}

    def ranked(values: np.ndarray, usable: np.ndarray, low: str, high: str) -> None:
        usable = usable & eligible & ~np.isnan(values)
        usable &= (usable.sum(axis=1) >= MIN_COVERAGE)[:, None]
        if usable.any():
            found[low], found[high] = tail_masks(values, usable, SHARE)

    with np.errstate(invalid="ignore", divide="ignore"):
        ranked(cap, cap > 0, "small_cap", "big_cap")
        # 시가총액이 분모라 값이 클수록 싸다
        ranked(equity / cap, equity > 0, "book_expensive", "book_cheap")
        ranked(income / cap, income > 0, "earnings_expensive", "earnings_cheap")
        covered = ((~np.isnan(income) & eligible).sum(axis=1) >= MIN_COVERAGE)[:, None]
        if (loss := (income <= 0) & eligible & covered).any():
            found["loss"] = loss
    return {f"valuation:{key}": value for key, value in found.items()}
