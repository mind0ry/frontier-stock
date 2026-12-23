"""거래소 달력 API: 특정 현지 날짜가 거래일인지 조회 (`GET /api/v1/market-calendar/{calendar}/{day}`)."""

from datetime import date
from typing import Literal

from fastapi import APIRouter

from frontier_analytics.api.schemas import CalendarDayOut
from frontier_analytics.instruments.calendar import is_session

router = APIRouter(prefix="/api/v1/market-calendar", tags=["instruments"])


@router.get("/{calendar}/{day}", response_model=CalendarDayOut)
def get_day(calendar: Literal["XKRX", "XNYS"], day: date):
    return {"calendar": calendar, "date": day, "is_session": is_session(calendar, day)}
