"""시장 전체 조회 API: 시장 상태(`GET /api/v1/market-regime`), 종목 스크리닝(`GET /api/v1/screener`)."""

from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import AwareDatetime
from sqlalchemy.orm import Session

from frontier_analytics.api.schemas import MarketRegimeOut, ScreenerOut
from frontier_analytics.db import get_session
from frontier_analytics.market_regime.service import current
from frontier_analytics.providers.registry import SYNTHETIC_SOURCES
from frontier_analytics.screening.service import DEFAULT_MIN_VALUE, Criteria, screen

router = APIRouter(prefix="/api/v1", tags=["market"])
SessionDep = Annotated[Session, Depends(get_session)]


@router.get("/market-regime", response_model=list[MarketRegimeOut])
def market_regime(session: SessionDep, as_of: AwareDatetime | None = None, include_synthetic: bool = False):
    return current(session, as_of, SYNTHETIC_SOURCES, include_synthetic)


@router.get("/screener", response_model=ScreenerOut)
def screener(
    session: SessionDep,
    currency: Literal["KRW", "USD"],
    sort: Literal["return_20d", "return_60d", "volume_ratio", "avg_value_20", "volatility_20d_annualized",
                  "close_vs_sma_60"] = "return_20d",
    order: Literal["desc", "asc"] = "desc",
    min_avg_value: Annotated[Decimal | None, Query(ge=0, description="20일 평균 거래대금 하한. 비우면 통화별 기본값")] = None,
    max_avg_value: Annotated[Decimal | None, Query(gt=0)] = None,
    min_volume_ratio: Annotated[Decimal | None, Query(gt=0)] = None,
    above_sma_60: bool = False,
    max_staleness_days: Annotated[int, Query(ge=0, le=30)] = 5,
    include_flagged: bool = False,
    limit: Annotated[int, Query(ge=1, le=200)] = 20,
    as_of: AwareDatetime | None = None,
    include_synthetic: bool = False,
):
    criteria = Criteria(currency, DEFAULT_MIN_VALUE[currency] if min_avg_value is None else min_avg_value, max_avg_value,
                        min_volume_ratio, above_sma_60, max_staleness_days, include_flagged)
    return screen(session, criteria, sort, order == "desc", limit, as_of, SYNTHETIC_SOURCES, include_synthetic)
