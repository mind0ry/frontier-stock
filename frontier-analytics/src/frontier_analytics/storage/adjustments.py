"""가격 조정(액면분할·병합·무상증자·권리락): 기준일과 비율만 저장하고, 읽을 때 원주가에 적용한다.

공급자의 수정주가 전체를 저장하지 않는 이유: 조정이 생길 때마다 과거 값 전체의 기준이 바뀌어 일부만 다시 받으면 섞이고,
과거 시점 재현에 미래의 분할 정보가 들어간다. 여기서는 읽는 일봉의 마지막 날까지 있었던 조정만 적용한다.
ratio는 기준일 이전 가격에 곱하는 값이다 (50:1 액면분할 = 0.02).
"""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Date, DateTime, ForeignKey, Numeric, String, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Mapped, Session, mapped_column

from frontier_analytics.storage.base import Base
from frontier_analytics.storage.market_data import DailyBarRecord

# 수정주가는 최소 단위로 반올림돼 있다. 방식이 확인되지 않아 이만큼의 차이는 같은 비율로 본다.
ROUNDING = {"KRW": Decimal(1), "USD": Decimal("0.01")}


class PriceAdjustment(Base):
    __tablename__ = "price_adjustments"

    instrument_id: Mapped[str] = mapped_column(ForeignKey("instruments.instrument_id"), primary_key=True)
    source: Mapped[str] = mapped_column(String(50), primary_key=True)
    # 새 기준 가격이 적용된 첫 거래일
    ex_date: Mapped[date] = mapped_column(Date, primary_key=True)
    ratio: Mapped[Decimal] = mapped_column(Numeric(20, 10))
    # 반올림 때문에 생기는 비율의 상대 오차 한도. 더 정확한 값이 들어올 때만 바꾼다.
    uncertainty: Mapped[Decimal] = mapped_column(Numeric(20, 10))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


@dataclass(frozen=True)
class Adjustment:
    ex_date: date
    ratio: Decimal
    uncertainty: Decimal = Decimal(0)


@dataclass(frozen=True)
class AdjustedBar:
    instrument_id: str
    trade_date: date
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: int
    available_at: datetime
    source: str


def _snap(ratio: Decimal, uncertainty: Decimal) -> Decimal:
    """오차 안에 정수 배(예: 1/50, 10)가 있으면 그 값으로 맞춘다."""
    inverse = 1 / ratio
    if (n := round(inverse)) >= 2 and abs(inverse / n - 1) <= uncertainty:
        return Decimal(1) / n
    if (n := round(ratio)) >= 2 and abs(ratio / n - 1) <= uncertainty:
        return Decimal(n)
    return ratio


def derive(raw: Sequence[tuple[date, Decimal]], adjusted: Mapping[date, Decimal], currency: str = "KRW") -> list[Adjustment]:
    """원주가와 수정주가의 비율이 바뀌는 날을 찾는다.

    날마다 가능한 비율 구간(반올림 오차 포함)을 구해, 앞 구간과 겹치지 않게 되는 날을 조정 기준일로 본다.
    """
    rounding = ROUNDING[currency]
    segments: list[tuple[date, Decimal, Decimal]] = []  # (첫날, 비율 하한, 상한)
    for day, close in sorted(raw):
        value = adjusted.get(day)
        if value is None or close <= 0 or value <= rounding:
            continue
        low, high = (value - rounding) / close, (value + rounding) / close
        if segments and low <= segments[-1][2] and high >= segments[-1][1]:
            first, old_low, old_high = segments[-1]
            segments[-1] = (first, max(low, old_low), min(high, old_high))
        else:
            segments.append((day, low, high))
    factors = [(day, Decimal(1) if lo <= 1 <= hi else (lo + hi) / 2, (hi - lo) / (hi + lo)) for day, lo, hi in segments]
    result = []
    for (_, before, error_a), (day, after, error_b) in zip(factors, factors[1:]):
        error = error_a + error_b
        result.append(Adjustment(day, _snap(before / after, error), error))
    return result


def apply(rows: Sequence[DailyBarRecord], adjustments: Iterable[Adjustment | PriceAdjustment]) -> list[AdjustedBar]:
    """한 종목·한 출처의 일봉(날짜순)을 마지막 날 기준 가격으로 맞춘다. 마지막 날 이후의 조정은 무시한다."""
    if not rows:
        return []
    pending = sorted((a for a in adjustments if a.ex_date <= rows[-1].trade_date), key=lambda a: a.ex_date)
    factor, result = Decimal(1), []
    for row in reversed(rows):
        while pending and row.trade_date < pending[-1].ex_date:
            factor *= pending.pop().ratio
        result.append(AdjustedBar(
            row.instrument_id, row.trade_date, row.open * factor, row.high * factor, row.low * factor, row.close * factor,
            row.volume if factor == 1 else int(row.volume / factor), row.available_at, row.source,
        ))
    return result[::-1]


def store(session: Session, instrument_id: str, source: str, adjustments: Iterable[Adjustment]) -> None:
    """커밋은 호출자 책임."""
    for item in adjustments:
        stmt = insert(PriceAdjustment).values(
            instrument_id=instrument_id, source=source, ex_date=item.ex_date, ratio=item.ratio, uncertainty=item.uncertainty)
        session.execute(stmt.on_conflict_do_update(
            index_elements=["instrument_id", "source", "ex_date"],
            set_={"ratio": stmt.excluded.ratio, "uncertainty": stmt.excluded.uncertainty},
            where=PriceAdjustment.uncertainty > stmt.excluded.uncertainty,
        ))


def load(session: Session, instrument_id: str, source: str) -> list[PriceAdjustment]:
    return list(session.scalars(
        select(PriceAdjustment)
        .where(PriceAdjustment.instrument_id == instrument_id, PriceAdjustment.source == source)
        .order_by(PriceAdjustment.ex_date)
    ))


def adjusted_bars(session: Session, rows: Sequence[DailyBarRecord]) -> list[AdjustedBar]:
    """저장된 조정을 불러와 적용한다. rows는 한 종목·한 출처의 날짜순 일봉."""
    return apply(rows, load(session, rows[0].instrument_id, rows[0].source)) if rows else []
