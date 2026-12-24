"""모의 계좌 일일 평가액과 같은 거래일의 시장 ETF 종가를 기록하고, 동일 비중 및 시장 대비 성과를 조회한다.

동일 비중 벤치마크는 첫 스냅샷에 대상 종목을 같은 비중으로 사서 보유한 경우다. 시장 비교는 첫 ETF 비교 가능
스냅샷부터 계산한다. 스냅샷 날짜는 한국 시간 기준이고, 시장 ETF 대조는 거래소 거래일 기준이다.
"""

import uuid
from bisect import bisect_right
from collections.abc import Sequence
from datetime import date, datetime, timezone
from decimal import Decimal
from math import prod
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import Date, DateTime, ForeignKey, Numeric, String, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Mapped, Session, mapped_column

from frontier_analytics.evaluation.performance import max_drawdown, relative_metrics
from frontier_analytics.paper_trading.models import PaperAccount
from frontier_analytics.paper_trading.reserve import raise_cash
from frontier_analytics.paper_trading.service import (
    PAPER_COSTS,
    apply_corporate_actions,
    get_account,
    latest_price,
    list_accounts,
    valuation,
)
from frontier_analytics.storage.adjustments import adjusted_bars, load
from frontier_analytics.storage.base import Base
from frontier_analytics.storage.market_data import DailyBarRecord, query_bars

LOCAL_TZ = ZoneInfo("Asia/Seoul")
# core 투자 판단 평가와 같은 기준 ETF: KODEX 200, SPDR S&P 500.
MARKET_BENCHMARKS = {"KRW": "XKRX:069500", "USD": "ARCX:SPY"}


class PaperEquitySnapshot(Base):
    __tablename__ = "paper_equity_snapshots"

    account_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("paper_accounts.id"), primary_key=True)
    snapshot_date: Mapped[date] = mapped_column(Date, primary_key=True)
    taken_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    equity: Mapped[Decimal] = mapped_column(Numeric(20, 6))
    cash: Mapped[Decimal] = mapped_column(Numeric(20, 6))
    # 기록할 때까지의 출금 합계와 보정 배수 (PaperAccount와 같은 뜻)
    withdrawn: Mapped[Decimal] = mapped_column(Numeric(20, 6), default=Decimal(0), server_default="0")
    flow_factor: Mapped[Decimal] = mapped_column(Numeric(24, 12), default=Decimal(1), server_default="1")
    market_value: Mapped[Decimal] = mapped_column(Numeric(20, 6))
    market_trade_date: Mapped[date | None] = mapped_column(Date)
    market_source: Mapped[str | None] = mapped_column(String(50))
    market_close: Mapped[Decimal | None] = mapped_column(Numeric(20, 6))


def undisturbed(row: PaperEquitySnapshot) -> Decimal:
    """출금하지 않았다면의 평가액. 수익률·낙폭·시장 비교는 모두 이 값으로 한다."""
    return row.equity * row.flow_factor


def _market_bar(
    session: Session, account: PaperAccount, positions: list[dict], now: datetime, synthetic_sources: tuple[str, ...],
) -> DailyBarRecord | None:
    # 현금만 보유한 전략 계좌는 대상 종목의 일봉으로 기준 거래일을 정한다.
    dates_and_sources = {(p["price_date"], p["price_source"]) for p in positions}
    if not positions:
        bars = [latest_price(session, instrument, now, synthetic_sources, account.allow_synthetic, account.data_source)
                for instrument in account.instrument_ids]
        dates_and_sources = {(bar.trade_date, bar.source) if bar else (None, None) for bar in bars}
    if len(dates_and_sources) != 1:
        return None
    day, source = dates_and_sources.pop()
    instrument_id = MARKET_BENCHMARKS.get(account.currency)
    if day is None or source is None or instrument_id is None:
        return None
    rows = query_bars(session, instrument_id, start=day, end=day, as_of=now, sources=[source], limit=1)
    return rows[0] if rows and rows[0].close > 0 else None


def take_snapshot(session: Session, account: PaperAccount, synthetic_sources: tuple[str, ...], now: datetime) -> None:
    """대기 주문·분할·배당을 반영한 평가액을 now의 한국 날짜로 저장한다. 커밋은 호출자."""
    apply_corporate_actions(session, account, synthetic_sources, now, commit=False)
    value = valuation(session, account, synthetic_sources, now)
    market = _market_bar(session, account, value["positions"], now, synthetic_sources)
    values = {
        "taken_at": now, "equity": value["equity"], "cash": account.cash, "market_value": value["market_value"],
        "withdrawn": account.withdrawn, "flow_factor": account.flow_factor,
        "market_trade_date": market.trade_date if market else None,
        "market_source": market.source if market else None,
        "market_close": market.close if market else None,
    }
    stmt = insert(PaperEquitySnapshot).values(
        account_id=account.id, snapshot_date=now.astimezone(LOCAL_TZ).date(), **values,
    )
    session.execute(stmt.on_conflict_do_update(
        index_elements=["account_id", "snapshot_date"], set_=values,
        where=PaperEquitySnapshot.taken_at <= stmt.excluded.taken_at,
    ))


def take_snapshots(session: Session, synthetic_sources: tuple[str, ...], now: datetime | None = None) -> int:
    """일반 모의 계좌의 현재 평가액을 오늘 날짜로 저장한다. 재생 계좌는 시계가 움직일 때 기록한다. 반환: 기록한 계좌 수."""
    now = now or datetime.now(timezone.utc)
    accounts = list_accounts(session)
    for account in accounts:
        # 전략이 없는 계좌도 출금 예정 금액에 모자란 현금을 매일 다시 마련한다 (대기 중인 매도가 있으면 더 팔지 않는다)
        raise_cash(session, account, PAPER_COSTS, synthetic_sources, now)
        take_snapshot(session, account, synthetic_sources, now)
    session.commit()
    return len(accounts)


def benchmark_curve(
    times: Sequence[datetime], closes: dict[str, list[tuple[datetime, Decimal]]], base_equity: Decimal
) -> list[Decimal] | None:
    """종목별 (알 수 있게 된 시각, 종가) 목록으로 동일 비중 보유 평가액을 만든다. 첫 시각에 가격이 없는 종목이 있으면 None."""
    if not times or not closes:
        return None
    ratios = [Decimal(0)] * len(times)
    for series in closes.values():
        known = [t for t, _ in series]
        prices = []
        for when in times:
            i = bisect_right(known, when)
            if i == 0:
                return None
            prices.append(series[i - 1][1])
        if prices[0] <= 0:
            return None
        for n, price in enumerate(prices):
            ratios[n] += price / prices[0]
    return [base_equity * r / len(closes) for r in ratios]


def _closes(
    session: Session, account: PaperAccount, instrument_id: str, until: datetime, synthetic_sources: tuple[str, ...]
) -> list[tuple[datetime, Decimal]]:
    rows = query_bars(
        session, instrument_id, as_of=until, sources=[account.data_source] if account.data_source else None,
        exclude_sources=() if account.data_source or account.allow_synthetic else synthetic_sources, limit=100_000,
    )
    # 출처가 섞이면 가장 최근 출처 하나만 쓴다 (전략 실행과 같은 규칙)
    rows = [r for r in rows if r.source == rows[-1].source]
    return sorted((r.available_at, r.close) for r in adjusted_bars(session, rows))


def market_comparison(
    session: Session, instrument_id: str | None, rows: Sequence[PaperEquitySnapshot],
) -> dict[date, tuple[Decimal, Decimal]]:
    """첫 비교 가능 스냅샷의 ETF·계좌를 공통 기준으로 사용한다."""
    base = next((r for r in rows if r.market_trade_date and r.market_source and r.market_close and r.equity > 0), None)
    if not instrument_id or base is None:
        return {}
    adjustments = load(session, instrument_id, base.market_source)
    result = {}
    for row in rows:
        if (row.market_source != base.market_source or not row.market_close or not row.market_trade_date
                or row.market_trade_date < base.market_trade_date):
            continue
        factor = prod(a.ratio for a in adjustments if base.market_trade_date < a.ex_date <= row.market_trade_date)
        market_return = row.market_close / (base.market_close * factor) - 1
        excess = undisturbed(row) / undisturbed(base) - 1 - market_return
        result[row.snapshot_date] = (round(market_return, 6), round(excess, 6))
    return result


def equity_history(session: Session, account_id: uuid.UUID, synthetic_sources: tuple[str, ...]) -> dict[str, Any]:
    account = get_account(session, account_id)
    rows = session.scalars(
        select(PaperEquitySnapshot)
        .where(PaperEquitySnapshot.account_id == account_id)
        .order_by(PaperEquitySnapshot.snapshot_date)
    ).all()
    benchmark = None
    if rows:
        closes = {i: _closes(session, account, i, rows[-1].taken_at, synthetic_sources) for i in account.instrument_ids}
        benchmark = benchmark_curve([r.taken_at for r in rows], closes, undisturbed(rows[0]))
    market_benchmark_id = MARKET_BENCHMARKS.get(account.currency)
    market = market_comparison(session, market_benchmark_id, rows)
    points = []
    for i, row in enumerate(rows):
        market_return, excess = market.get(row.snapshot_date, (None, None))
        points.append({
            "date": row.snapshot_date, "equity": row.equity, "cash": row.cash, "market_value": row.market_value,
            "withdrawn": row.withdrawn, "adjusted_equity": undisturbed(row),
            "benchmark_equity": benchmark[i] if benchmark else None,
            "market_trade_date": row.market_trade_date, "market_source": row.market_source,
            "market_return": market_return, "market_excess_return": excess,
        })
    metrics: dict[str, Any] = {"days": len(rows)}
    if rows and rows[0].equity > 0:
        values = [undisturbed(r) for r in rows]
        curve = [(r.snapshot_date.isoformat(), v) for r, v in zip(rows, values)]
        metrics["return_since_first_snapshot"] = round(float(values[-1] / values[0] - 1), 6)
        metrics["max_drawdown"] = max_drawdown(values)
        if benchmark:
            metrics |= relative_metrics(curve, [(d, b) for (d, _), b in zip(curve, benchmark)], values[0])
    return {"account_id": account.id, "points": points, "metrics": metrics, "market_benchmark_id": market_benchmark_id}
