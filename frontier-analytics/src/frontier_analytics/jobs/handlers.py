"""작업 종류별 입력 스키마·최대 시도 횟수·실행 함수. 동기 API와 같은 요청 스키마와 서비스 함수를 쓴다.

DomainError는 다시 해도 같은 결과이므로 재시도하지 않는다(UpstreamError 제외). 그 밖의 예외와 수집 실패는 재시도한다.
replay는 실행마다 새 이벤트를 발행하므로 재시도하면 중복된다 → 1회만 시도한다.
"""

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel
from sqlalchemy.orm import Session

from frontier_analytics.api.schemas import (
    BacktestRequest,
    DailyBarIngestRequest,
    DailyPipelineRequest,
    FinancialsIngestRequest,
    InstrumentIngestRequest,
    MacroIngestRequest,
    MarketBarsIngestRequest,
    NewsIngestRequest,
    PatternStudyRequest,
    PortfolioBacktestRequest,
    ReplayRequest,
    ReplayStrategyComparisonRequest,
    WalkForwardRequest,
)
from frontier_analytics.backtest import service as backtests
from frontier_analytics.backtest.engine import CostModel
from frontier_analytics.collectors.batch import ingest_daily_bars, ingest_instruments
from frontier_analytics.collectors.market import ingest_market_bars
from frontier_analytics.collectors.models import IngestionRun
from frontier_analytics.config import Settings, event_thresholds
from frontier_analytics.errors import DomainError
from frontier_analytics.fundamentals.service import ingest_financials
from frontier_analytics.macro.service import ingest_macro
from frontier_analytics.news_intelligence.service import ingest_news
from frontier_analytics.paper_trading import market_pick
from frontier_analytics.paper_trading.replay_comparison import run_comparison
from frontier_analytics.paper_trading.service import PAPER_COSTS, list_accounts
from frontier_analytics.paper_trading.snapshots import take_snapshots
from frontier_analytics.paper_trading.strategy_runner import run_strategy
from frontier_analytics.pattern_research.service import run_study
from frontier_analytics.pipelines.daily import run_daily
from frontier_analytics.providers.registry import SYNTHETIC_SOURCES, get_provider
from frontier_analytics.replay import service as replay


class RunStrategyRequest(BaseModel):
    account_id: uuid.UUID


class RetryableJobError(Exception):
    """일시적일 수 있는 실패 (공급자 장애 등)."""


def _ingestion_result(run: IngestionRun) -> dict[str, Any]:
    if run.status == "failed":
        raise RetryableJobError(f"ingestion run {run.id} failed: {run.error}")
    return {"resource": "ingestion/runs", "id": str(run.id), "status": run.status}


def _instruments(session: Session, body: InstrumentIngestRequest, settings: Settings, _job_id: uuid.UUID) -> dict[str, Any]:
    return _ingestion_result(ingest_instruments(session, get_provider(body.provider, settings, "instruments")))


def _daily_bars(session: Session, body: DailyBarIngestRequest, settings: Settings, _job_id: uuid.UUID) -> dict[str, Any]:
    thresholds = event_thresholds(settings) if settings.event_detection_enabled else None
    return _ingestion_result(ingest_daily_bars(
        session, get_provider(body.provider, settings, "daily_bars"), body.instrument_ids, body.start, body.end, thresholds,
        SYNTHETIC_SOURCES,
    ))


def _backtest(session: Session, body: BacktestRequest, settings: Settings, _job_id: uuid.UUID) -> dict[str, Any]:
    run = backtests.run_and_store(
        session, body.instrument_id, body.strategy, body.params, body.start, body.end, body.data_source,
        body.initial_cash, CostModel(**body.costs.model_dump()), SYNTHETIC_SOURCES,
    )
    return {"resource": "backtests", "id": str(run.id)}


def _walk_forward(session: Session, body: WalkForwardRequest, settings: Settings, _job_id: uuid.UUID) -> dict[str, Any]:
    run = backtests.run_walk_forward_and_store(
        session, body.instrument_id, body.strategy, body.param_grid, body.start, body.end, body.data_source,
        body.train_bars, body.test_bars, body.objective, body.initial_cash, CostModel(**body.costs.model_dump()),
        SYNTHETIC_SOURCES,
    )
    return {"resource": "backtests", "id": str(run.id)}


def _portfolio(session: Session, body: PortfolioBacktestRequest, settings: Settings, _job_id: uuid.UUID) -> dict[str, Any]:
    run = backtests.run_portfolio_and_store(
        session, body.instrument_ids, body.strategy, body.params, body.start, body.end, body.data_source,
        body.initial_cash, CostModel(**body.costs.model_dump()), body.rebalance_every, SYNTHETIC_SOURCES,
    )
    return {"resource": "backtests", "id": str(run.id)}


def _replay(session: Session, body: ReplayRequest, settings: Settings, _job_id: uuid.UUID) -> dict[str, Any]:
    run = replay.start_replay(session, body.instrument_ids, body.start, body.end, body.data_source, body.publish)
    return {"resource": "replay/runs", "id": str(run.id)}


def _replay_comparison(session: Session, body: ReplayStrategyComparisonRequest, settings: Settings, job_id: uuid.UUID) -> dict[str, Any]:
    return run_comparison(session, body, job_id, allow_synthetic_providers=settings.allow_synthetic_providers)


def _run_strategy(session: Session, body: RunStrategyRequest, settings: Settings, _job_id: uuid.UUID) -> dict[str, Any]:
    outcome = run_strategy(session, body.account_id, PAPER_COSTS, SYNTHETIC_SOURCES)
    result = {"resource": "paper/accounts", "id": str(body.account_id), "orders": outcome["orders"]}
    if "warnings" in outcome:
        result["warnings"] = outcome["warnings"]
    return result


def _daily_pipeline(session: Session, body: DailyPipelineRequest, settings: Settings, _job_id: uuid.UUID) -> dict[str, Any]:
    thresholds = event_thresholds(settings) if settings.event_detection_enabled else None
    outcome = run_daily(session, get_provider(body.provider, settings, "daily_bars"), body.instrument_ids, body.lookback_days,
                        body.run_strategies, thresholds, SYNTHETIC_SOURCES)
    return {"resource": "ingestion/runs", "id": outcome["ingestion_run_id"], **outcome}


def _watch(session: Session, instrument_ids: list[str]) -> list[str]:
    """입력이 비면 전략 계좌들의 종목."""
    return instrument_ids or sorted({i for a in list_accounts(session) if a.strategy for i in a.instrument_ids})


def _news(session: Session, body: NewsIngestRequest, settings: Settings, _job_id: uuid.UUID) -> dict[str, Any]:
    provider = get_provider(body.provider, settings, "news")
    return _ingestion_result(ingest_news(
        session, provider, _watch(session, body.instrument_ids), body.lookback_days, start=body.start, end=body.end,
        publish_events=body.publish_events,
    ))


def _financials(session: Session, body: FinancialsIngestRequest, settings: Settings, _job_id: uuid.UUID) -> dict[str, Any]:
    provider = get_provider(body.provider, settings, "financials", include_share_counts=body.include_share_counts)
    return _ingestion_result(ingest_financials(session, provider, _watch(session, body.instrument_ids), body.years))


def _macro(session: Session, body: MacroIngestRequest, settings: Settings, _job_id: uuid.UUID) -> dict[str, Any]:
    return _ingestion_result(ingest_macro(session, get_provider(body.provider, settings, "macro"), body.lookback_days))


def _market_bars(session: Session, body: MarketBarsIngestRequest, settings: Settings, _job_id: uuid.UUID) -> dict[str, Any]:
    provider = get_provider(body.provider, settings, "market_bars")
    run = ingest_market_bars(session, provider, body.max_days)
    result = _ingestion_result(run)
    if not run.params.get("caught_up"):
        return result
    # 전 종목 시세가 최신이 된 뒤에만 전 종목 규칙 계좌를 돌린다
    accounts = [a.id for a in list_accounts(session) if a.strategy == market_pick.NAME and a.data_source == provider.info.source]
    outcomes = []
    for account_id in accounts:
        try:
            outcome = run_strategy(session, account_id, PAPER_COSTS, SYNTHETIC_SOURCES)
            outcomes.append({"account_id": str(account_id), "orders": len(outcome["orders"]), "skipped": outcome.get("skipped")})
        except DomainError as exc:
            # 계좌 하나의 오류가 수집 결과와 다른 계좌를 막지 않는다
            session.rollback()
            outcomes.append({"account_id": str(account_id), "error": exc.message})
    if accounts:
        take_snapshots(session, SYNTHETIC_SOURCES)
    return result | {"strategies": outcomes}


def _pattern_study(session: Session, body: PatternStudyRequest, settings: Settings, job_id: uuid.UUID) -> dict[str, Any]:
    record = run_study(session, job_id, body.data_source, body.horizons, body.split_date, PAPER_COSTS,
                       body.data_source in SYNTHETIC_SOURCES)
    return {"resource": "pattern-studies", "id": str(record.id), "counts": record.summary["counts"]}


@dataclass(frozen=True)
class JobKind:
    schema: type[BaseModel]
    run: Callable[[Session, Any, Settings, uuid.UUID], dict[str, Any]]
    max_attempts: int = 3


JOB_KINDS: dict[str, JobKind] = {
    "ingest_instruments": JobKind(InstrumentIngestRequest, _instruments),
    "ingest_daily_bars": JobKind(DailyBarIngestRequest, _daily_bars),
    "backtest": JobKind(BacktestRequest, _backtest),
    "walk_forward": JobKind(WalkForwardRequest, _walk_forward),
    "portfolio_backtest": JobKind(PortfolioBacktestRequest, _portfolio),
    "replay": JobKind(ReplayRequest, _replay, max_attempts=1),
    "replay_strategy_comparison": JobKind(ReplayStrategyComparisonRequest, _replay_comparison),
    "run_strategy": JobKind(RunStrategyRequest, _run_strategy),
    "daily_pipeline": JobKind(DailyPipelineRequest, _daily_pipeline),
    "ingest_news": JobKind(NewsIngestRequest, _news),
    "ingest_financials": JobKind(FinancialsIngestRequest, _financials),
    "ingest_macro": JobKind(MacroIngestRequest, _macro),
    "ingest_market_bars": JobKind(MarketBarsIngestRequest, _market_bars),
    "pattern_study": JobKind(PatternStudyRequest, _pattern_study),
}
