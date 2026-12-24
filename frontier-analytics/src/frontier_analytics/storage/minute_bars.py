"""minute_bars 테이블(1분봉)과 저장·조회 함수. 단타 규칙의 모의 매매와 과거 검증에 쓴다.

한 번 저장한 분봉은 바꾸지 않는다(같은 키가 다시 오면 버린다). 이미 계산한 체결이 나중에 달라지지 않게 하기 위해서다.
관심 종목 수십 개만 받으므로 Postgres에 둔다(1년에 약 300만 행). 전 종목으로 넓히면 Parquet으로 옮긴다.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import DateTime, ForeignKey, String, func, select
from sqlalchemy.dialects.postgresql import BIGINT, insert
from sqlalchemy.orm import Mapped, Session, mapped_column

from frontier_analytics.storage.base import Base
from frontier_analytics.storage.market_data import PRICE, UPSERT_CHUNK

KST = ZoneInfo("Asia/Seoul")
ONE_MINUTE = timedelta(minutes=1)


@dataclass(frozen=True)
class MinuteBar:
    """공급자가 주는 1분봉. bar_time은 그 1분의 시작, available_at은 그 1분이 끝나 값을 알 수 있게 된 때."""

    instrument_id: str
    bar_time: datetime
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: int
    source: str

    def __post_init__(self) -> None:
        if self.bar_time.tzinfo is None:
            raise ValueError("bar_time must be timezone-aware")
        if not (0 < self.low <= min(self.open, self.close) and max(self.open, self.close) <= self.high) or self.volume < 0:
            raise ValueError(f"inconsistent minute bar for {self.instrument_id} at {self.bar_time.isoformat()}")


class MinuteBarRecord(Base):
    __tablename__ = "minute_bars"

    instrument_id: Mapped[str] = mapped_column(ForeignKey("instruments.instrument_id"), primary_key=True)
    source: Mapped[str] = mapped_column(String(50), primary_key=True)
    bar_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), primary_key=True, index=True)
    open: Mapped[Decimal] = mapped_column(PRICE)
    high: Mapped[Decimal] = mapped_column(PRICE)
    low: Mapped[Decimal] = mapped_column(PRICE)
    close: Mapped[Decimal] = mapped_column(PRICE)
    volume: Mapped[int] = mapped_column(BIGINT)
    available_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


def day_span(day: date) -> tuple[datetime, datetime]:
    start = datetime.combine(day, time(0), KST)
    return start, start + timedelta(days=1)


def store_minutes(session: Session, bars: Sequence[MinuteBar], now: datetime) -> int:
    """새 분봉만 저장한다(커밋은 호출자). 반환: 새로 들어간 행 수."""
    rows = [{"instrument_id": b.instrument_id, "source": b.source, "bar_time": b.bar_time, "open": b.open, "high": b.high, "low": b.low,
             "close": b.close, "volume": b.volume, "available_at": b.bar_time + ONE_MINUTE, "observed_at": now} for b in bars]
    stored = 0
    for i in range(0, len(rows), UPSERT_CHUNK):
        stored += session.execute(insert(MinuteBarRecord).values(rows[i:i + UPSERT_CHUNK]).on_conflict_do_nothing()).rowcount
    return stored


def load_day(session: Session, source: str, day: date, as_of: datetime | None = None,
             instrument_ids: Sequence[str] | None = None) -> dict[str, list[MinuteBarRecord]]:
    """그날의 분봉을 종목별로 시간순으로. as_of를 주면 그때까지 끝난 분봉만."""
    start, end = day_span(day)
    query = (select(MinuteBarRecord)
             .where(MinuteBarRecord.source == source, MinuteBarRecord.bar_time >= start, MinuteBarRecord.bar_time < end)
             .order_by(MinuteBarRecord.instrument_id, MinuteBarRecord.bar_time))
    if as_of is not None:
        query = query.where(MinuteBarRecord.available_at <= as_of)
    if instrument_ids is not None:
        query = query.where(MinuteBarRecord.instrument_id.in_(instrument_ids))
    found: dict[str, list[MinuteBarRecord]] = {}
    for row in session.scalars(query):
        found.setdefault(row.instrument_id, []).append(row)
    return found


def last_times(session: Session, source: str, day: date) -> dict[str, datetime]:
    """그날 종목별로 마지막으로 저장한 분봉의 시각."""
    start, end = day_span(day)
    return dict(session.execute(
        select(MinuteBarRecord.instrument_id, func.max(MinuteBarRecord.bar_time))
        .where(MinuteBarRecord.source == source, MinuteBarRecord.bar_time >= start, MinuteBarRecord.bar_time < end)
        .group_by(MinuteBarRecord.instrument_id)).tuples().all())


def stored_days(session: Session, source: str, start: date | None = None, end: date | None = None) -> list[date]:
    """분봉이 있는 날(한국 날짜)."""
    day = func.date(func.timezone("Asia/Seoul", MinuteBarRecord.bar_time))
    query = select(day).where(MinuteBarRecord.source == source).group_by(day).order_by(day)
    if start is not None:
        query = query.where(MinuteBarRecord.bar_time >= day_span(start)[0])
    if end is not None:
        query = query.where(MinuteBarRecord.bar_time < day_span(end)[1])
    return list(session.scalars(query))


def coverage(session: Session) -> list[dict]:
    """출처별로 분봉이 며칠 치, 언제까지 있는지."""
    day = func.date(func.timezone("Asia/Seoul", MinuteBarRecord.bar_time))
    rows = session.execute(
        select(MinuteBarRecord.source, func.count(func.distinct(day)), func.min(MinuteBarRecord.bar_time),
               func.max(MinuteBarRecord.bar_time), func.count(func.distinct(MinuteBarRecord.instrument_id)))
        .group_by(MinuteBarRecord.source).order_by(MinuteBarRecord.source)).all()
    return [{"source": source, "days": days, "first_bar_at": first, "last_bar_at": last, "instruments": instruments}
            for source, days, first, last, instruments in rows]
