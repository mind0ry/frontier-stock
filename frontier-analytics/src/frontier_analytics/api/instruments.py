"""종목·시세 API: 종목 검색·문장에서 종목 찾기·조회·등록(PUT), 일봉 조회(as_of 시점 필터, 합성 데이터 기본 제외),
시점 기준 Market Context, 재무 보고서."""

from datetime import date, datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response, status
from pydantic import AwareDatetime, BaseModel, Field
from sqlalchemy.orm import Session

from frontier_analytics.api.schemas import CashDividendOut, CashDividendPut, DailyBarOut, DailyBarsResponse, FinancialsOut, MarketContextOut
from frontier_analytics.config import get_settings
from frontier_analytics.db import get_session
from frontier_analytics.errors import DomainError, to_http
from frontier_analytics.fundamentals.dividends import list_dividends, register
from frontier_analytics.fundamentals.service import list_financials
from frontier_analytics.instruments import service
from frontier_analytics.instruments.mentions import mentioned_instruments
from frontier_analytics.instruments.schemas import Exchange, InstrumentOut, InstrumentUpsert
from frontier_analytics.market_context.builder import build_context
from frontier_analytics.providers.registry import SYNTHETIC_SOURCES
from frontier_analytics.storage.market_data import query_bars

router = APIRouter(prefix="/api/v1/instruments", tags=["instruments"])
SessionDep = Annotated[Session, Depends(get_session)]


@router.get("", response_model=list[InstrumentOut])
def search_instruments(
    session: SessionDep,
    q: Annotated[str | None, Query(max_length=100)] = None,
    exchange: Exchange | None = None,
    active_only: bool = True,
    limit: Annotated[int, Query(ge=1, le=500)] = 50,
):
    return service.search_instruments(session, q, exchange, active_only, limit)


class MentionsRequest(BaseModel):
    text: str = Field(min_length=1, max_length=20000)
    limit: int = Field(default=5, ge=1, le=20)


@router.post("/mentions", response_model=list[InstrumentOut])
def find_mentions(body: MentionsRequest, session: SessionDep):
    """문장에 나온 종목을 나온 순서대로 찾는다. 이름·코드·별칭을 글자로 비교한다."""
    return mentioned_instruments(session, body.text, body.limit)


@router.get("/{instrument_id}", response_model=InstrumentOut)
def get_instrument(instrument_id: str, session: SessionDep):
    try:
        return service.get_instrument(session, instrument_id)
    except DomainError as exc:
        raise to_http(exc)


@router.put("/{instrument_id}", response_model=InstrumentOut)
def upsert_instrument(instrument_id: str, body: InstrumentUpsert, response: Response, session: SessionDep):
    if body.instrument_id != instrument_id:
        raise to_http(DomainError(f"path {instrument_id} does not match body {body.instrument_id}"))
    instrument, created = service.upsert_instrument(session, body)
    if created:
        response.status_code = status.HTTP_201_CREATED
    return instrument


@router.get("/{instrument_id}/bars/daily", response_model=DailyBarsResponse)
def daily_bars(
    instrument_id: str,
    session: SessionDep,
    start: date | None = None,
    end: date | None = None,
    as_of: Annotated[datetime | None, Query(description="이 시각까지 알 수 있었던 일봉만 (timezone 필수)")] = None,
    source: Annotated[list[str] | None, Query()] = None,
    include_synthetic: bool = False,
    adjusted: bool = False,
    limit: Annotated[int, Query(ge=1, le=10000)] = 5000,
):
    try:
        service.get_instrument(session, instrument_id)
    except DomainError as exc:
        raise to_http(exc)
    if as_of is not None and as_of.tzinfo is None:
        raise to_http(DomainError("as_of must include timezone"))
    bars = query_bars(
        session,
        instrument_id,
        start=start,
        end=end,
        as_of=as_of,
        sources=source,
        exclude_sources=() if include_synthetic else SYNTHETIC_SOURCES,
        adjusted=adjusted,
        limit=limit,
    )
    return DailyBarsResponse(
        instrument_id=instrument_id, as_of=as_of, bars=[DailyBarOut.model_validate(b) for b in bars]
    )


@router.get("/{instrument_id}/context", response_model=MarketContextOut)
def market_context(
    instrument_id: str,
    session: SessionDep,
    as_of: Annotated[datetime | None, Query(description="기준 시각 (timezone 필수, 생략 시 현재)")] = None,
    include_synthetic: bool = False,
    data_source: Annotated[str | None, Query(max_length=50, description="이 출처의 일봉만 사용")] = None,
):
    if as_of is not None and as_of.tzinfo is None:
        raise to_http(DomainError("as_of must include timezone"))
    try:
        return build_context(session, instrument_id, as_of, SYNTHETIC_SOURCES, include_synthetic, data_source)
    except DomainError as exc:
        raise to_http(exc)


@router.get("/{instrument_id}/financials", response_model=list[FinancialsOut])
def financials(
    instrument_id: str,
    session: SessionDep,
    as_of: Annotated[datetime | None, Query(description="이 시각까지 공개된 보고서만 (timezone 필수)")] = None,
    include_synthetic: bool = False,
    limit: Annotated[int, Query(ge=1, le=40)] = 8,
):
    if as_of is not None and as_of.tzinfo is None:
        raise to_http(DomainError("as_of must include timezone"))
    return list_financials(session, instrument_id, as_of, SYNTHETIC_SOURCES, include_synthetic, limit)


@router.put("/{instrument_id}/dividends/{ex_date}", response_model=CashDividendOut)
def put_dividend(instrument_id: str, ex_date: date, body: CashDividendPut, session: SessionDep):
    try:
        instrument = service.get_instrument(session, instrument_id)
        if body.pay_date < ex_date:
            raise DomainError("pay_date must be on or after ex_date")
        if body.synthetic and not get_settings().allow_synthetic_providers:
            raise DomainError("synthetic dividends are disabled")
        return register(session, instrument_id, ex_date, instrument.currency, body.model_dump())
    except DomainError as exc:
        raise to_http(exc)


@router.get("/{instrument_id}/dividends", response_model=list[CashDividendOut])
def dividends(instrument_id: str, session: SessionDep, as_of: AwareDatetime | None = None, include_synthetic: bool = False):
    try:
        service.get_instrument(session, instrument_id)
    except DomainError as exc:
        raise to_http(exc)
    return list_dividends(session, instrument_id, as_of or datetime.now(timezone.utc), include_synthetic)
