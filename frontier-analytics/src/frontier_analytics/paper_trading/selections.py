"""전 종목 규칙 계좌의 선정 이력과 성적: 달마다 고른 종목과 피한 종목이 그 뒤 얼마나 올랐는지 비교한다.

- 살 수 있었던 첫 장의 시가부터 다음 선정일(없으면 가장 최근 일봉)의 종가까지, 종목마다 같은 비중으로 평균한 수익률이다. 비용은 빼지 않는다.
- 피한 종목이 고른 종목보다 덜 올랐으면 피할 조건이 그 달에는 도움이 된 것이다. 한두 달의 차이는 우연일 수 있다.
- 그날 일봉이 없는 종목(거래정지 등)은 평균에서 빼고 수를 따로 센다.
"""

import uuid
from collections.abc import Iterable
from datetime import date, datetime, timezone
from math import prod
from typing import Any

from sqlalchemy import Date, DateTime, ForeignKey, func, select
from sqlalchemy.dialects.postgresql import JSONB, insert
from sqlalchemy.orm import Mapped, Session, mapped_column

from frontier_analytics.instruments.calendar import next_open_day
from frontier_analytics.paper_trading.models import PaperAccount
from frontier_analytics.paper_trading.service import get_account
from frontier_analytics.storage.adjustments import PriceAdjustment
from frontier_analytics.storage.base import Base
from frontier_analytics.storage.market_data import DailyBarRecord

MAX_SELECTIONS = 36


class PaperSelection(Base):
    __tablename__ = "paper_selections"

    account_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("paper_accounts.id"), primary_key=True)
    # 선정에 쓴 마지막 일봉의 날짜
    trade_date: Mapped[date] = mapped_column(Date, primary_key=True)
    state: Mapped[dict[str, Any]] = mapped_column(JSONB)
    selected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


def record(session: Session, account: PaperAccount, trade_date: date, state: dict[str, Any], now: datetime) -> None:
    """선정 기록을 남긴다. 같은 날짜는 처음 것만 둔다. 커밋은 호출자."""
    session.execute(insert(PaperSelection).values(account_id=account.id, trade_date=trade_date, state=state, selected_at=now)
                    .on_conflict_do_nothing())


def _returns(session: Session, source: str, ids: Iterable[str], start: date, end: date) -> dict[str, float]:
    """start 시가부터 end 종가까지의 수익률. 분할·권리락을 반영하고, 어느 한쪽이라도 일봉이 없으면 뺀다."""
    ids = set(ids)
    bar = DailyBarRecord
    known = [bar.source == source, bar.adjusted.is_(False), bar.instrument_id.in_(ids)]
    opens = dict(session.execute(select(bar.instrument_id, bar.open).where(*known, bar.trade_date == start)).tuples().all())
    closes = dict(session.execute(select(bar.instrument_id, bar.close).where(*known, bar.trade_date == end)).tuples().all())
    ratios: dict[str, list] = {}
    for instrument_id, ratio in session.execute(select(PriceAdjustment.instrument_id, PriceAdjustment.ratio).where(
            PriceAdjustment.source == source, PriceAdjustment.instrument_id.in_(ids), PriceAdjustment.ex_date > start,
            PriceAdjustment.ex_date <= end)):
        ratios.setdefault(instrument_id, []).append(ratio)
    return {i: float(closes[i] / (opens[i] * prod(ratios.get(i, []))) - 1) for i in opens.keys() & closes.keys() if opens[i] > 0}


def _average(returns: dict[str, float], ids: list[str]) -> tuple[float | None, int]:
    values = [returns[i] for i in ids if i in returns]
    return (round(sum(values) / len(values), 6) if values else None), len(values)


def selection_history(session: Session, account_id: uuid.UUID, limit: int = MAX_SELECTIONS) -> list[dict[str, Any]]:
    """최근 선정부터. 아직 살 수 있는 장이 열리지 않았거나 일봉이 없으면 수익률은 None이다."""
    account = get_account(session, account_id)
    now = account.replay_clock or datetime.now(timezone.utc)
    rows = list(session.scalars(select(PaperSelection).where(PaperSelection.account_id == account_id)
                                .order_by(PaperSelection.trade_date.desc()).limit(limit)))
    bar = DailyBarRecord
    known = [bar.source == account.data_source, bar.adjusted.is_(False), bar.available_at <= now]
    latest = session.scalar(select(func.max(bar.trade_date)).where(*known)) if rows else None
    result, following = [], None
    for row in rows:
        picked = [p["instrument_id"] for p in row.state.get("picked", [])]
        excluded = [e["instrument_id"] for e in row.state.get("excluded", [])]
        end = following or latest
        start = session.scalar(select(func.min(bar.trade_date)).where(
            *known, bar.trade_date >= next_open_day(account.currency, row.selected_at)))
        returns = _returns(session, account.data_source, [*picked, *excluded], start, end) if start and end and start <= end else {}
        (picked_return, picked_priced), (excluded_return, excluded_priced) = _average(returns, picked), _average(returns, excluded)
        by_reason = {}
        for key, name in row.state.get("labels", {}).items():
            value, count = _average(returns, [e["instrument_id"] for e in row.state.get("excluded", []) if key in e["reasons"]])
            if count:
                by_reason[key] = {"label": name, "count": count, "return": value}
        result.append({
            "trade_date": row.trade_date, "start": start if returns else None, "end": end if returns else None,
            "ongoing": following is None, "resting": bool(row.state.get("resting")),
            "picked": len(picked), "picked_priced": picked_priced, "picked_return": picked_return,
            "excluded": len(excluded), "excluded_priced": excluded_priced, "excluded_return": excluded_return,
            "difference": round(picked_return - excluded_return, 6) if picked_return is not None and excluded_return is not None else None,
            "by_reason": by_reason,
        })
        following = row.trade_date
    return result
