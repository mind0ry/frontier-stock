"""재무 데이터 수집·조회: 주식 종목의 보고서를 저장하고, as_of까지 알 수 있었던 보고서와 비율(성장률·이익률·부채비율)을 준다."""

import logging
from collections.abc import Mapping, Sequence
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from frontier_analytics.collectors.batch import finish_run, start_run
from frontier_analytics.collectors.models import IngestionRun
from frontier_analytics.errors import DomainError
from frontier_analytics.fundamentals.models import BALANCE, INCOME, FinancialReport, FinancialReportRecord
from frontier_analytics.instruments.models import Instrument
from frontier_analytics.providers.base import FinancialsProvider, ProviderError

logger = logging.getLogger(__name__)
_RATIO = Decimal("0.0001")


def _text(values: Mapping[str, Decimal]) -> dict[str, str]:
    return {k: format(v, "f") for k, v in values.items()}


def store(session: Session, reports: Sequence[FinancialReport]) -> int:
    """새 보고서 또는 기존 보고서의 미수집 주식 수를 저장한다. 반환: 저장한 건수."""
    stored = 0
    for r in reports:
        stmt = insert(FinancialReportRecord).values(
            instrument_id=r.instrument_id, source=r.source, report_id=r.report_id, period_end=r.period_end,
            months=r.months, basis=r.basis, currency=r.currency, values=_text(r.values), prior=_text(r.prior),
            available_at=r.available_at, observed_at=r.observed_at, shares_outstanding=r.shares_outstanding,
            shares_cover_company=r.shares_cover_company if r.shares_outstanding is not None else None,
            shares_observed_at=r.observed_at if r.shares_outstanding is not None else None,
        )
        # 이 기능 전에 저장된 보고서에는 같은 공시의 주식 수만 채운다. 기존 재무 수치는 그대로 보존한다.
        stmt = stmt.on_conflict_do_update(
            constraint="uq_financial_reports_report",
            set_={"shares_outstanding": stmt.excluded.shares_outstanding,
                  "shares_cover_company": stmt.excluded.shares_cover_company,
                  "shares_observed_at": stmt.excluded.shares_observed_at},
            where=FinancialReportRecord.shares_outstanding.is_(None) & stmt.excluded.shares_outstanding.is_not(None),
        )
        # INSERT의 rowcount는 드라이버에 따라 -1이 될 수 있어 RETURNING으로 센다
        inserted = session.execute(stmt.returning(FinancialReportRecord.id)).all()
        stored += len(inserted)
    return stored


def ingest_financials(
    session: Session, provider: FinancialsProvider, instrument_ids: Sequence[str], years: int, now: datetime | None = None
) -> IngestionRun:
    """최근 years년의 보고서를 수집한다. ETF 등 재무제표가 없는 종목은 건너뛴다."""
    now = now or datetime.now(timezone.utc)
    targets = sorted(session.scalars(
        select(Instrument.instrument_id).where(Instrument.instrument_id.in_(instrument_ids), Instrument.asset_type == "stock")))
    if not targets:
        raise DomainError("no stock instruments to ingest: pass instrument_ids or create strategy accounts")
    since = (now - timedelta(days=366 * years)).date()
    run = start_run(session, provider, "financials", {"instrument_ids": targets, "since": since.isoformat()})
    try:
        reports = provider.fetch_financials(targets, since)
        run.rows_received = len(reports)
        run.rows_stored = store(session, reports)
        warnings = getattr(provider, "warnings", [])
        run.issues = [{"severity": "warning", "code": "provider_warning", "message": w} for w in warnings]
        return finish_run(session, run, "partial" if warnings else "succeeded")
    except ProviderError as exc:
        session.rollback()
        return finish_run(session, run, "failed", str(exc))
    except Exception as exc:
        session.rollback()
        logger.exception("financials ingestion failed")
        return finish_run(session, run, "failed", type(exc).__name__)


def _ratio(top: Decimal | None, bottom: Decimal | None) -> Decimal | None:
    """분모가 0 이하(적자·자본잠식)면 비율이 뜻을 잃으므로 비운다."""
    return None if top is None or bottom is None or bottom <= 0 else (top / bottom).quantize(_RATIO)


def summarize(record: FinancialReportRecord) -> dict[str, Any]:
    values = {k: Decimal(v) for k, v in record.values.items()}
    prior = {k: Decimal(v) for k, v in record.prior.items()}

    def growth(name: str) -> Decimal | None:
        ratio = _ratio(values.get(name), prior.get(name))
        return None if ratio is None else ratio - 1

    return {
        "report_id": record.report_id, "source": record.source, "period_end": record.period_end, "months": record.months,
        "basis": record.basis, "currency": record.currency, "available_at": record.available_at,
        **{name: values.get(name) for name in (*INCOME, *BALANCE)},
        "revenue_growth": growth("revenue"), "operating_income_growth": growth("operating_income"),
        "operating_margin": _ratio(values.get("operating_income"), values.get("revenue")),
        "debt_ratio": _ratio(values.get("liabilities"), values.get("equity")),
    }


def list_financials(
    session: Session, instrument_id: str, as_of: datetime | None, synthetic_sources: Sequence[str], include_synthetic: bool,
    limit: int = 8, months: int | None = None,
) -> list[dict[str, Any]]:
    """최근 결산 기간부터. 같은 기간은 as_of까지 나온 가장 최신(정정) 보고서 하나만 준다."""
    query = (
        select(FinancialReportRecord)
        .distinct(FinancialReportRecord.period_end)
        .where(FinancialReportRecord.instrument_id == instrument_id,
               FinancialReportRecord.available_at <= (as_of or datetime.now(timezone.utc)))
        .order_by(FinancialReportRecord.period_end.desc(), FinancialReportRecord.available_at.desc(),
                  FinancialReportRecord.report_id.desc())
        .limit(limit)
    )
    if months:
        query = query.where(FinancialReportRecord.months == months)
    if not include_synthetic:
        query = query.where(FinancialReportRecord.source.not_in(synthetic_sources))
    return [summarize(r) for r in session.scalars(query)]

