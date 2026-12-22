"""모의 계좌 일일 평가액 기록과 시계열 성과: 날짜별 스냅샷 저장(같은 날은 갱신), 최대 낙폭·동일 비중 벤치마크 대비 초과수익.

벤치마크는 첫 스냅샷 시점에 계좌 대상 종목을 동일 비중으로 사서 보유한 경우다(비용 미반영). 각 스냅샷 시각까지
알 수 있었던 종가만 쓴다. 날짜는 한국 시간 기준이다.
"""

import uuid
from bisect import bisect_right
from collections.abc import Sequence
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import Date, DateTime, ForeignKey, Numeric, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Mapped, Session, mapped_column

from frontier_analytics.evaluation.performance import max_drawdown, relative_metrics
from frontier_analytics.paper_trading.models import PaperAccount
from frontier_analytics.paper_trading.service import apply_corporate_actions, get_account, list_accounts, valuation
from frontier_analytics.storage.adjustments import adjusted_bars
from frontier_analytics.storage.base import Base
from frontier_analytics.storage.market_data import query_bars

LOCAL_TZ = ZoneInfo("Asia/Seoul")


class PaperEquitySnapshot(Base):
    __tablename__ = "paper_equity_snapshots"

    account_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("paper_accounts.id"), primary_key=True)
    snapshot_date: Mapped[date] = mapped_column(Date, primary_key=True)
    taken_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    equity: Mapped[Decimal] = mapped_column(Numeric(20, 6))
    cash: Mapped[Decimal] = mapped_column(Numeric(20, 6))
    market_value: Mapped[Decimal] = mapped_column(Numeric(20, 6))


def take_snapshots(session: Session, synthetic_sources: tuple[str, ...], now: datetime | None = None) -> int:
    """모든 모의 계좌의 현재 평가액을 오늘 날짜로 저장한다. 반환: 기록한 계좌 수."""
    now = now or datetime.now(timezone.utc)
    accounts = list_accounts(session)
    for account in accounts:
        apply_corporate_actions(session, account, synthetic_sources, now)
        value = valuation(session, account, synthetic_sources)
        values = {"taken_at": now, "equity": value["equity"], "cash": account.cash, "market_value": value["market_value"]}
        session.execute(
            insert(PaperEquitySnapshot)
            .values(account_id=account.id, snapshot_date=now.astimezone(LOCAL_TZ).date(), **values)
            .on_conflict_do_update(index_elements=["account_id", "snapshot_date"], set_=values)
        )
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
        benchmark = benchmark_curve([r.taken_at for r in rows], closes, rows[0].equity)
    points = [
        {"date": r.snapshot_date, "equity": r.equity, "cash": r.cash, "market_value": r.market_value,
         "benchmark_equity": benchmark[i] if benchmark else None}
        for i, r in enumerate(rows)
    ]
    metrics: dict[str, Any] = {"days": len(rows)}
    if rows and rows[0].equity > 0:
        curve = [(r.snapshot_date.isoformat(), r.equity) for r in rows]
        metrics["return_since_first_snapshot"] = round(float(rows[-1].equity / rows[0].equity - 1), 6)
        metrics["max_drawdown"] = max_drawdown([r.equity for r in rows])
        if benchmark:
            metrics |= relative_metrics(curve, [(d, b) for (d, _), b in zip(curve, benchmark)], rows[0].equity)
    return {"account_id": account.id, "points": points, "metrics": metrics}
