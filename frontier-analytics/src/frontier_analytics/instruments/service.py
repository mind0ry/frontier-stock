"""종목 마스터 로직: 등록·갱신(upsert), 조회, 거래소·이름/코드 검색."""

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from frontier_analytics.errors import NotFound
from frontier_analytics.instruments.models import Instrument
from frontier_analytics.instruments.schemas import InstrumentUpsert


def upsert_instrument(session: Session, data: InstrumentUpsert, commit: bool = True) -> tuple[Instrument, bool]:
    """반환: (종목, 새로 생성 여부)."""
    instrument = session.get(Instrument, data.instrument_id)
    created = instrument is None
    if created:
        instrument = Instrument(instrument_id=data.instrument_id)
        session.add(instrument)
    instrument.exchange = data.exchange
    instrument.symbol = data.symbol.upper()
    instrument.name = data.name
    instrument.currency = data.currency
    instrument.asset_type = data.asset_type
    instrument.is_active = data.is_active
    instrument.listed_on = data.listed_on
    instrument.delisted_on = data.delisted_on
    instrument.external_ids = {**(instrument.external_ids or {}), **data.external_ids}
    instrument.source = data.source
    if commit:
        session.commit()
        session.refresh(instrument)
    return instrument, created


def get_instrument(session: Session, instrument_id: str) -> Instrument:
    instrument = session.get(Instrument, instrument_id)
    if instrument is None:
        raise NotFound(f"instrument {instrument_id} not found")
    return instrument


def search_instruments(
    session: Session, q: str | None = None, exchange: str | None = None, active_only: bool = True, limit: int = 50
) -> list[Instrument]:
    query = select(Instrument).order_by(Instrument.instrument_id).limit(limit)
    if exchange:
        query = query.where(Instrument.exchange == exchange)
    if active_only:
        query = query.where(Instrument.is_active.is_(True))
    if q:
        pattern = f"%{q}%"
        query = query.where(or_(Instrument.symbol.ilike(pattern), Instrument.name.ilike(pattern)))
    return list(session.scalars(query))
