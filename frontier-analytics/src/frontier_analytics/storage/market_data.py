"""daily_bars 테이블 모델과 저장·조회 함수. 일봉은 Postgres에 두고, 분봉·틱 같은 대용량은 추후 Parquet+DuckDB로 저장한다.

같은 (종목, 날짜, 출처, 수정주가 여부)는 한 행이며, 값이 바뀌어 다시 들어오면 덮어쓰고 revision을 올린다.
조회 시 as_of를 주면 available_at <= as_of 인 행만 반환한다 (REPLAY 미래 정보 차단).
"""

from collections.abc import Sequence
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, Numeric, String, UniqueConstraint, func, select
from sqlalchemy.dialects.postgresql import BIGINT, insert
from sqlalchemy.orm import Mapped, Session, mapped_column

from frontier_analytics.normalization.bars import DailyBar
from frontier_analytics.storage.base import Base

# 가격 정밀도: 정수부 14자리 + 소수 6자리 (KRW 정수, USD 소수 모두 수용)
PRICE = Numeric(20, 6)
# 한 INSERT에 넣을 최대 행 수 (Postgres 바인드 파라미터 65535개 제한 대비)
UPSERT_CHUNK = 2000
CSV_SOURCE_PREFIX = "csv-"


class DailyBarRecord(Base):
    __tablename__ = "daily_bars"
    __table_args__ = (
        UniqueConstraint("instrument_id", "trade_date", "source", "adjusted", name="uq_daily_bars_key"),
    )

    id: Mapped[int] = mapped_column(BIGINT, primary_key=True, autoincrement=True)
    instrument_id: Mapped[str] = mapped_column(ForeignKey("instruments.instrument_id"), index=True)
    trade_date: Mapped[date] = mapped_column(Date, index=True)
    open: Mapped[Decimal] = mapped_column(PRICE)
    high: Mapped[Decimal] = mapped_column(PRICE)
    low: Mapped[Decimal] = mapped_column(PRICE)
    close: Mapped[Decimal] = mapped_column(PRICE)
    volume: Mapped[int] = mapped_column(BIGINT)
    currency: Mapped[str] = mapped_column(String(3))
    adjusted: Mapped[bool] = mapped_column(Boolean)
    source: Mapped[str] = mapped_column(String(50))
    available_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revision: Mapped[int] = mapped_column(Integer, default=1)
    ingestion_run_id: Mapped[str | None] = mapped_column(String(36))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


# 연구용 CSV는 호출자가 출처를 지정할 때만 사용한다.
DEFAULT_PRICE_SOURCE = ~DailyBarRecord.source.startswith(CSV_SOURCE_PREFIX)


def upsert_bars(session: Session, bars: Sequence[DailyBar], ingestion_run_id: str | None = None) -> int:
    """일봉 저장 (커밋은 호출자 책임). 반환: 처리한 행 수."""
    if not bars:
        return 0
    rows = [
        {
            "instrument_id": b.instrument_id,
            "trade_date": b.trade_date,
            "open": b.open,
            "high": b.high,
            "low": b.low,
            "close": b.close,
            "volume": b.volume,
            "currency": b.currency,
            "adjusted": b.adjusted,
            "source": b.source,
            "available_at": b.available_at,
            "observed_at": b.observed_at,
            "revision": 1,
            "ingestion_run_id": ingestion_run_id,
        }
        for b in bars
    ]
    for i in range(0, len(rows), UPSERT_CHUNK):
        session.execute(_upsert_statement(rows[i : i + UPSERT_CHUNK]))
    return len(rows)


def _upsert_statement(rows: list[dict]):
    stmt = insert(DailyBarRecord).values(rows)
    excluded = stmt.excluded
    table = DailyBarRecord.__table__.c
    changed = (
        table.open.is_distinct_from(excluded.open)
        | table.high.is_distinct_from(excluded.high)
        | table.low.is_distinct_from(excluded.low)
        | table.close.is_distinct_from(excluded.close)
        | table.volume.is_distinct_from(excluded.volume)
    )
    return stmt.on_conflict_do_update(
        constraint="uq_daily_bars_key",
        set_={
            "open": excluded.open,
            "high": excluded.high,
            "low": excluded.low,
            "close": excluded.close,
            "volume": excluded.volume,
            "available_at": excluded.available_at,
            "observed_at": excluded.observed_at,
            "ingestion_run_id": excluded.ingestion_run_id,
            "revision": table.revision + 1,
            "updated_at": func.now(),
        },
        # 값이 같은 재수집은 아무것도 바꾸지 않는다 (revision 유지).
        where=changed,
    )


def query_bars(
    session: Session,
    instrument_id: str,
    start: date | None = None,
    end: date | None = None,
    as_of: datetime | None = None,
    sources: Sequence[str] | None = None,
    exclude_sources: Sequence[str] = (),
    adjusted: bool = False,
    limit: int = 5000,
) -> list[DailyBarRecord]:
    query = (
        select(DailyBarRecord)
        .where(DailyBarRecord.instrument_id == instrument_id, DailyBarRecord.adjusted.is_(adjusted))
        .order_by(DailyBarRecord.trade_date, DailyBarRecord.source)
        .limit(limit)
    )
    if start:
        query = query.where(DailyBarRecord.trade_date >= start)
    if end:
        query = query.where(DailyBarRecord.trade_date <= end)
    if as_of:
        query = query.where(DailyBarRecord.available_at <= as_of)
    if sources:
        query = query.where(DailyBarRecord.source.in_(sources))
    else:
        query = query.where(DEFAULT_PRICE_SOURCE)
    if exclude_sources:
        query = query.where(DailyBarRecord.source.not_in(exclude_sources))
    return list(session.scalars(query))
