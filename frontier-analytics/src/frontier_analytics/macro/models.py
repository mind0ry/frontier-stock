"""경제지표 정의(SERIES)와 관측값 모델(MacroObservation, macro_observations 테이블).

값이 나중에 고쳐지면(개정·기준연도 변경) 기존 행을 두고 새 행을 추가해, 과거 시점 조회가 당시 값을 돌려주게 한다.
"""

import uuid
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Date, DateTime, Index, Numeric, String, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column

from frontier_analytics.storage.base import Base


@dataclass(frozen=True)
class Series:
    name: str
    unit: str
    # level(금리·환율 등 값 자체) | index(물가처럼 전년 대비 상승률로 읽는 지수)
    kind: str = "level"


SERIES: dict[str, Series] = {
    "KR_BASE_RATE": Series("한국은행 기준금리", "%"),
    "KR_GOV_3Y": Series("한국 국고채 3년", "%"),
    "USD_KRW": Series("원/달러 환율(매매기준율)", "원"),
    "KR_CPI": Series("한국 소비자물가지수", "지수", "index"),
    "US_FED_RATE": Series("미국 기준금리 상단", "%"),
    "US_GOV_10Y": Series("미국 국채 10년", "%"),
    "US_CPI": Series("미국 소비자물가지수(계절조정 전)", "지수", "index"),
    "US_UNEMPLOYMENT": Series("미국 실업률", "%"),
}


@dataclass(frozen=True)
class MacroPoint:
    series_id: str
    # 관측 대상 날짜 (월간 지표는 그 달 1일)
    day: date
    value: Decimal
    source: str
    available_at: datetime


class MacroObservation(Base):
    __tablename__ = "macro_observations"
    __table_args__ = (Index("ix_macro_observations_lookup", "series_id", "source", "day", "available_at"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    series_id: Mapped[str] = mapped_column(String(50))
    source: Mapped[str] = mapped_column(String(50))
    day: Mapped[date] = mapped_column(Date)
    value: Mapped[Decimal] = mapped_column(Numeric(20, 6))
    available_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
