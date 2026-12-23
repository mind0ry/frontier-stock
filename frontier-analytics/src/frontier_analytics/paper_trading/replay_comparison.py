"""동일한 시세·가상 시계·자본에서 규칙 전략을 재생하고 공통 구간의 계좌 성과를 비교한다."""

import uuid
from datetime import datetime, time, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from frontier_analytics.api.schemas import ComparisonOut, ReplayComparisonInput, ReplayStrategyComparisonRequest
from frontier_analytics.errors import Conflict, DomainError
from frontier_analytics.instruments.service import get_instrument
from frontier_analytics.jobs.models import AnalyticsJob
from frontier_analytics.news_intelligence.strategy_data import load_strategy_disclosures
from frontier_analytics.paper_trading.comparison import compare
from frontier_analytics.paper_trading.models import PaperAccount
from frontier_analytics.paper_trading.replay import MAX_ADVANCE, TICK, advance
from frontier_analytics.paper_trading.service import PAPER_COSTS, create_account
from frontier_analytics.paper_trading.snapshots import LOCAL_TZ
from frontier_analytics.providers.registry import SYNTHETIC_SOURCES
from frontier_analytics.storage.market_data import query_bars
from frontier_analytics.strategy_engine.base import Bar, CapitalRaisePause, build_strategy


def _prepare_accounts(session: Session, request: ReplayStrategyComparisonRequest, job_id: uuid.UUID,
                      start: datetime, end: datetime, synthetic: bool) -> list[uuid.UUID]:
    # 같은 작업을 넘겨받은 worker가 동시에 계좌를 만들지 않도록 작업 행을 초기 설정 동안만 잠근다.
    session.scalars(select(AnalyticsJob.id).where(AnalyticsJob.id == job_id).with_for_update()).one()
    names = {f"replay:{job_id}:{case.name}": case for case in request.strategies}
    existing = {account.name: account for account in session.scalars(
        select(PaperAccount).where(PaperAccount.name.in_(names)))}
    accounts = []
    for name, case in names.items():
        account = existing.get(name)
        if account is None:
            account = create_account(
                session, name, request.currency, request.initial_cash, synthetic, f"규칙 전략 비교 {job_id}",
                case.strategy, case.params, request.instrument_ids, request.data_source, "quant", start, commit=False,
            )
        elif (account.replay_clock is None or not start <= account.replay_clock <= end
              or (account.currency, account.initial_cash, account.allow_synthetic, account.strategy,
                  account.strategy_params, account.instrument_ids, account.data_source, account.comparison_group)
              != (request.currency, request.initial_cash, synthetic, case.strategy, case.params,
                  request.instrument_ids, request.data_source, "quant")):
            raise Conflict(f"account {name} does not match this replay comparison")
        accounts.append(account)
    session.commit()
    return [account.id for account in accounts]


def check_inputs(session: Session, request: ReplayComparisonInput, *, allow_synthetic_providers: bool):
    """기간·통화·일봉을 확인한다. 반환: (합성 여부, 시작 시각, 종료 시각, [(종목, 일봉)])."""
    synthetic = request.data_source in SYNTHETIC_SOURCES
    if synthetic and not (request.allow_synthetic and allow_synthetic_providers):
        raise DomainError("synthetic comparison requires allow_synthetic and enabled synthetic providers")
    start = datetime.combine(request.start, time.min, LOCAL_TZ)
    end = datetime.combine(request.end, TICK, LOCAL_TZ)
    if end > datetime.now(timezone.utc) or end - start > MAX_ADVANCE:
        raise DomainError(f"comparison requires a completed period of at most {MAX_ADVANCE.days} days")

    inputs = []
    for instrument_id in request.instrument_ids:
        instrument = get_instrument(session, instrument_id)
        if instrument.currency != request.currency:
            raise DomainError(f"{instrument_id} does not trade in {request.currency}")
        rows = query_bars(session, instrument_id, start=request.start, end=request.end, as_of=end,
                          sources=[request.data_source], limit=MAX_ADVANCE.days + 1)
        if len(rows) < 2:
            raise DomainError(f"{instrument_id} requires at least two {request.data_source} bars in the comparison period")
        inputs.append((instrument, rows))
    return synthetic, start, end, inputs


def run_comparison(session: Session, request: ReplayStrategyComparisonRequest, job_id: uuid.UUID,
                   *, allow_synthetic_providers: bool) -> dict:
    synthetic, start, end, inputs = check_inputs(session, request, allow_synthetic_providers=allow_synthetic_providers)
    warnings = []
    for case in request.strategies:
        try:
            strategy = build_strategy(case.strategy, case.params)
        except (TypeError, ValueError) as exc:
            raise DomainError(f"invalid strategy {case.name}: {exc}") from exc
        if isinstance(strategy, CapitalRaisePause):
            for instrument, rows in inputs:
                bars = [Bar(row.trade_date.isoformat(), row.open, row.high, row.low, row.close, row.volume, row.available_at)
                        for row in rows]
                coverage = load_strategy_disclosures(session, instrument, bars, strategy, request.data_source, synthetic)
                warnings.extend({"case": case.name, **warning} for warning in coverage.warnings)

    accounts = _prepare_accounts(session, request, job_id, start, end, synthetic)
    for account_id in accounts:
        advance(session, account_id, end, PAPER_COSTS, SYNTHETIC_SOURCES)
    report = compare(session, request.currency, accounts, include_synthetic=synthetic, replay=True)
    cases = [{"name": case.name, "account_id": str(account_id)}
             for case, account_id in zip(request.strategies, accounts, strict=True)]
    return {"resource": "paper/comparison", "data_source": request.data_source, "synthetic": synthetic,
            "cases": cases, "comparison": ComparisonOut.model_validate(report).model_dump(mode="json", by_alias=True),
            "warnings": warnings}
