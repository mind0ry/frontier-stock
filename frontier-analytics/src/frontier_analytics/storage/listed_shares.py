"""종목별 상장주식수. 앞서 저장한 값과 달라진 날만 저장한다 (trade_date = 그 값을 처음 본 거래일)."""

from collections.abc import Mapping
from datetime import date, datetime

from sqlalchemy import BigInteger, Date, DateTime, ForeignKey, String, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Mapped, Session, mapped_column

from frontier_analytics.storage.base import Base


class ListedShares(Base):
    __tablename__ = "listed_shares"

    instrument_id: Mapped[str] = mapped_column(ForeignKey("instruments.instrument_id"), primary_key=True)
    source: Mapped[str] = mapped_column(String(50), primary_key=True)
    trade_date: Mapped[date] = mapped_column(Date, primary_key=True)
    shares: Mapped[int] = mapped_column(BigInteger)
    available_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


def known_shares(session: Session, source: str, before: date | None = None) -> dict[str, int]:
    """종목마다 마지막으로 저장한 주식 수. before를 주면 그날보다 앞서 저장한 것만."""
    table = ListedShares
    query = select(table.instrument_id, table.shares).where(table.source == source).distinct(table.instrument_id).order_by(
        table.instrument_id, table.trade_date.desc())
    return dict(session.execute(query.where(table.trade_date < before) if before else query).tuples().all())


def store_changes(session: Session, source: str, day: date, shares: Mapping[str, int], known: dict[str, int],
                  available_at: datetime) -> int:
    """known과 다른 값만 저장하고 known을 고친다. 커밋은 호출자. 반환: 저장한 수."""
    changed = {i: n for i, n in shares.items() if n > 0 and known.get(i) != n}
    if changed:
        stmt = insert(ListedShares).values([
            {"instrument_id": i, "source": source, "trade_date": day, "shares": n, "available_at": available_at}
            for i, n in changed.items()])
        session.execute(stmt.on_conflict_do_update(index_elements=["instrument_id", "source", "trade_date"],
                                                   set_={"shares": stmt.excluded.shares}))
        known.update(changed)
    return len(changed)
