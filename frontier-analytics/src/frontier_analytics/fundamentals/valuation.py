"""가격과 공시의 조회 시점을 맞춰 유통 주식 가치·최근 12개월 PER·PBR을 계산한다."""

from collections.abc import Sequence
from datetime import datetime
from decimal import Decimal
from math import prod

from sqlalchemy import select
from sqlalchemy.orm import Session

from frontier_analytics.fundamentals.models import FinancialReportRecord
from frontier_analytics.storage.adjustments import PriceAdjustment
from frontier_analytics.storage.market_data import DailyBarRecord

_RATIO = Decimal("0.0001")
# 52·53주 결산과 월 길이 차이를 허용하되 다른 회계 분기는 사용하지 않는다.
_PERIOD_SLACK = 15


def _value(report: FinancialReportRecord, account: str) -> Decimal | None:
    raw = report.values.get(account)
    value = Decimal(raw) if raw is not None else None
    return value if value is not None and value.is_finite() else None


def trailing_net_income(reports: Sequence[FinancialReportRecord]) -> Decimal | None:
    """최신 누적 순이익에 직전 연간 순이익을 더하고 전년 같은 누적 분기를 뺀다."""
    latest = reports[0]
    current = _value(latest, "net_income")
    if current is None or latest.months == 12:
        return current
    annual = next((r for r in reports[1:] if r.months == 12 and
                   abs((latest.period_end - r.period_end).days - latest.months * 365 / 12) <= _PERIOD_SLACK), None)
    prior = next((r for r in reports[1:] if r.months == latest.months and
                  abs((latest.period_end - r.period_end).days - 365) <= _PERIOD_SLACK), None)
    if annual is None or prior is None:
        return None
    annual_value, prior_value = _value(annual, "net_income"), _value(prior, "net_income")
    return current + annual_value - prior_value if annual_value is not None and prior_value is not None else None


def build_valuation(
    session: Session, price: DailyBarRecord, as_of: datetime, synthetic_sources: tuple[str, ...],
    adjustments: Sequence[PriceAdjustment],
) -> dict | None:
    if price.close <= 0:
        return None
    report = FinancialReportRecord
    query = select(report).where(
        report.instrument_id == price.instrument_id, report.currency == price.currency,
        report.available_at <= as_of, report.period_end <= price.trade_date,
    )
    if price.source in synthetic_sources:
        query = query.where(report.source.in_(synthetic_sources))
    else:
        query = query.where(report.source.not_in(synthetic_sources))
    query = query.order_by(report.period_end.desc(), report.available_at.desc(), report.report_id.desc())
    share_report = session.scalar(query.where(report.shares_outstanding.is_not(None)).limit(1))
    if share_report is None or not share_report.shares_outstanding:
        return None
    factor = prod(a.ratio for a in adjustments if share_report.period_end < a.ex_date <= price.trade_date)
    shares = int((Decimal(share_report.shares_outstanding) / factor).to_integral_value())
    if shares <= 0:
        return None
    market_cap = price.close * shares
    result = {
        "shares_outstanding": shares, "reported_shares": share_report.shares_outstanding,
        "shares_period_end": share_report.period_end, "shares_source": share_report.source,
        "shares_report_id": share_report.report_id, "shares_available_at": share_report.available_at,
        "shares_observed_at": share_report.shares_observed_at,
        "market_cap": market_cap, "company_wide": bool(share_report.shares_cover_company),
        "financial_period_end": None, "net_income_ttm": None, "per": None, "pbr": None,
    }
    if share_report.shares_cover_company:
        reports = list(session.scalars(query.where(report.source == share_report.source, report.basis == share_report.basis)
                                       .distinct(report.period_end).limit(8)))
        latest = reports[0]
        income, equity = trailing_net_income(reports), _value(latest, "equity")
        result.update(financial_period_end=latest.period_end, net_income_ttm=income,
                      per=(market_cap / income).quantize(_RATIO) if income is not None and income > 0 else None,
                      pbr=(market_cap / equity).quantize(_RATIO) if equity is not None and equity > 0 else None)
    return result
