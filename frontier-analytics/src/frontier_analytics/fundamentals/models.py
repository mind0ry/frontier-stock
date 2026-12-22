"""재무 데이터 모델: 보고서 1건의 주요 계정(FinancialReport)과 저장 테이블(financial_reports).

손익 항목은 회계연도 시작부터의 누적값이고 기간은 months(3·6·9·12)로 표시한다. 정정 보고서는 새 접수번호로 따로 저장해
과거 시점 조회에 나중에 정정된 값이 섞이지 않게 한다.
"""

import uuid
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import BigInteger, Boolean, Date, DateTime, ForeignKey, Integer, String, UniqueConstraint, Uuid, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from frontier_analytics.storage.base import Base

INCOME = ("revenue", "operating_income", "net_income")
BALANCE = ("assets", "liabilities", "equity")


@dataclass(frozen=True)
class FinancialReport:
    instrument_id: str
    source: str
    # 접수번호 (OpenDART rcept_no, SEC accession number)
    report_id: str
    period_end: date
    months: int
    # consolidated(연결) | separate(별도)
    basis: str
    currency: str
    values: dict[str, Decimal]
    # 같은 보고서에 적힌 전년 같은 기간의 손익
    prior: dict[str, Decimal]
    available_at: datetime
    observed_at: datetime = field(compare=False)
    shares_outstanding: int | None = None
    shares_cover_company: bool = False


class FinancialReportRecord(Base):
    __tablename__ = "financial_reports"
    __table_args__ = (
        UniqueConstraint("instrument_id", "source", "report_id", "period_end", name="uq_financial_reports_report"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    instrument_id: Mapped[str] = mapped_column(ForeignKey("instruments.instrument_id"))
    source: Mapped[str] = mapped_column(String(50))
    report_id: Mapped[str] = mapped_column(String(50))
    period_end: Mapped[date] = mapped_column(Date)
    months: Mapped[int] = mapped_column(Integer)
    basis: Mapped[str] = mapped_column(String(20))
    currency: Mapped[str] = mapped_column(String(10))
    # 금액은 정밀도를 지키려고 문자열로 저장한다
    values: Mapped[dict[str, Any]] = mapped_column(JSONB)
    prior: Mapped[dict[str, Any]] = mapped_column(JSONB)
    available_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    shares_outstanding: Mapped[int | None] = mapped_column(BigInteger)
    shares_cover_company: Mapped[bool | None] = mapped_column(Boolean)
    shares_observed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
