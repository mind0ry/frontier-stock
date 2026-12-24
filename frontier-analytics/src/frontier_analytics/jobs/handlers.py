"""작업 종류별 입력 스키마·최대 시도 횟수·실행 함수. 동기 API와 같은 요청 스키마와 서비스 함수를 쓴다.

DomainError는 다시 해도 같은 결과이므로 재시도하지 않는다(UpstreamError 제외). 그 밖의 예외와 수집 실패는 재시도한다.
replay는 실행마다 새 이벤트를 발행하므로 재시도하면 중복된다 → 1회만 시도한다.
"""

import uuid
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from frontier_analytics.api.schemas import (
    BacktestRequest,
    DailyBarIngestRequest,
    DailyPipelineRequest,
    FinancialsIngestRequest,
    InstrumentIngestRequest,
    MacroIngestRequest,
    DayTradeBacktestRequest,
    ListedSharesIngestRequest,
    MinuteBarsIngestRequest,
    MarketBarsIngestRequest,
    NewsIngestRequest,
    PatternStudyRequest,
    IssuePlaybookRequest,
    PickBacktestRequest,
    PortfolioBacktestRequest,
    ReplayRequest,
    ReplayStrategyComparisonRequest,
    WalkForwardRequest,
)
from frontier_analytics.backtest import service as backtests
from frontier_analytics.backtest.engine import CostModel
from frontier_analytics.collectors.batch import ingest_daily_bars, ingest_instruments
from frontier_analytics.collectors.market import ingest_listed_shares, ingest_market_bars
from frontier_analytics.collectors.models import IngestionRun
from frontier_analytics.config import Settings, event_thresholds
from frontier_analytics.errors import DomainError
from frontier_analytics.fundamentals.service import ingest_financials
from frontier_analytics.instruments.models import Instrument
from frontier_analytics.macro.service import ingest_macro
from frontier_analytics.news_intelligence.service import ingest_news
from frontier_analytics.collectors.minutes import ingest_minute_bars
from frontier_analytics.instruments.calendar import is_session
from frontier_analytics.paper_trading import day_runner, day_trade, market_pick
from frontier_analytics.paper_trading import allocation
from frontier_analytics.paper_trading.allocation import ISSUE, uses
from frontier_analytics.pattern_research.issues import latest_playbook, run_playbook
from frontier_analytics.paper_trading.models import PaperPosition
from frontier_analytics.paper_trading.pick_backtest import run_backtest
from frontier_analytics.paper_trading.replay_comparison import run_comparison
from frontier_analytics.paper_trading.service import PAPER_COSTS, list_accounts
from frontier_analytics.paper_trading.snapshots import take_snapshots
from frontier_analytics.paper_trading.strategy_runner import run_strategy
from frontier_analytics.pattern_research.service import run_study
from frontier_analytics.pipelines.daily import run_daily
from frontier_analytics.providers.data_go_kr import SOURCE as MARKET_SOURCE
from frontier_analytics.providers.registry import SYNTHETIC_SOURCES, get_provider
from frontier_analytics.replay import service as replay


# 전 종목 재무를 나눠 받을 때 작업 하나가 맡는 종목 수 (FinancialsIngestRequest.instrument_ids의 상한과 같다)
LISTED_BATCH = 200
# 이슈별 대응표를 다시 만드는 간격. 시세가 들어오는 날마다 한 번 배운다
RELEARN_AFTER = timedelta(hours=20)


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
    """입력이 비면 전략 계좌의 대상 종목과 모의 계좌가 보유한 종목 (전 종목 규칙 계좌는 대상 종목이 없고 보유 종목만 있다)."""
    if instrument_ids:
        return instrument_ids
    accounts = list_accounts(session)
    held = session.scalars(select(PaperPosition.instrument_id).where(
        PaperPosition.quantity > 0, PaperPosition.account_id.in_([a.id for a in accounts])).distinct())
    return sorted({i for a in accounts if a.strategy for i in a.instrument_ids} | set(held))


def _news(session: Session, body: NewsIngestRequest, settings: Settings, _job_id: uuid.UUID) -> dict[str, Any]:
    provider = get_provider(body.provider, settings, "news")
    run = ingest_news(
        session, provider, _watch(session, body.instrument_ids), body.lookback_days, start=body.start, end=body.end,
        publish_events=body.publish_events,
    )
    result = _ingestion_result(run)
    # 새 공시가 들어왔으면 다음 장이 열리기 전에 이슈 매매가 보게 한다. 과거분 수집(start 지정)에서는 하지 않는다
    if run.rows_stored and body.start is None and not provider.info.synthetic:
        outcomes = []
        for account_id in [a.id for a in list_accounts(session) if a.strategy == allocation.NAME]:
            try:
                outcome = run_strategy(session, account_id, PAPER_COSTS, SYNTHETIC_SOURCES, part=ISSUE)
                outcomes.append({"account_id": str(account_id), "orders": len(outcome["orders"]), "skipped": outcome["skipped"]})
            except DomainError as exc:
                session.rollback()
                outcomes.append({"account_id": str(account_id), "error": exc.message})
        if outcomes:
            result["strategies"] = outcomes
    return result


def _financials(session: Session, body: FinancialsIngestRequest, settings: Settings, _job_id: uuid.UUID) -> dict[str, Any]:
    provider = get_provider(body.provider, settings, "financials", include_share_counts=body.include_share_counts)
    if body.listed_offset is None:
        return _ingestion_result(ingest_financials(session, provider, _watch(session, body.instrument_ids), body.years))
    # 국내 상장 보통주를 종목 ID 순으로 나눠 받는다 (우선주·스팩 제외: 조건별 연구의 대상과 같다)
    targets = list(session.scalars(
        select(Instrument.instrument_id)
        .where(Instrument.asset_type == "stock", Instrument.exchange.in_(("XKRX", "XKOS")), Instrument.is_active.is_(True),
               Instrument.symbol.endswith("0"), ~Instrument.name.contains("스팩"))
        .order_by(Instrument.instrument_id).offset(body.listed_offset).limit(LISTED_BATCH)))
    if not targets:
        return {"resource": "ingestion/runs", "id": None, "status": "succeeded", "instruments": 0, "next_offset": None}
    result = _ingestion_result(ingest_financials(session, provider, targets, body.years))
    return result | {"instruments": len(targets),
                     "next_offset": body.listed_offset + LISTED_BATCH if len(targets) == LISTED_BATCH else None}


def _macro(session: Session, body: MacroIngestRequest, settings: Settings, _job_id: uuid.UUID) -> dict[str, Any]:
    return _ingestion_result(ingest_macro(session, get_provider(body.provider, settings, "macro"), body.lookback_days))


def _market_bars(session: Session, body: MarketBarsIngestRequest, settings: Settings, _job_id: uuid.UUID) -> dict[str, Any]:
    provider = get_provider(body.provider, settings, "market_bars")
    run = ingest_market_bars(session, provider, body.max_days)
    result = _ingestion_result(run)
    if not run.params.get("caught_up"):
        return result
    # 전 종목 시세가 최신이 된 뒤에만 전 종목 규칙 계좌를 돌린다
    accounts = [a.id for a in list_accounts(session) if uses(a, market_pick.NAME) and a.data_source == provider.info.source]
    outcomes = []
    for account_id in accounts:
        try:
            outcome = run_strategy(session, account_id, PAPER_COSTS, SYNTHETIC_SOURCES, part=(market_pick.NAME, ISSUE))
            outcomes.append({"account_id": str(account_id), "orders": len(outcome["orders"]), "skipped": outcome.get("skipped")})
        except DomainError as exc:
            # 계좌 하나의 오류가 수집 결과와 다른 계좌를 막지 않는다
            session.rollback()
            outcomes.append({"account_id": str(account_id), "error": exc.message})
    if accounts:
        take_snapshots(session, SYNTHETIC_SOURCES)
    relearn = _relearn(session, provider.info.source)
    return result | {"strategies": outcomes} | ({"issue_playbook_job": relearn} if relearn else {})


def _relearn(session: Session, source: str) -> str | None:
    """이슈 매매를 하는 계좌가 있고 오늘 아직 배우지 않았으면, 새로 들어온 시세로 모의매매 결과를 배우는 작업을 넣는다."""
    from frontier_analytics.jobs.models import AnalyticsJob
    from frontier_analytics.jobs.service import add_job

    if not any(a.strategy == allocation.NAME and a.data_source == source for a in list_accounts(session)):
        return None
    latest, now = latest_playbook(session, source), datetime.now(timezone.utc)
    if latest is not None and now - latest.created_at < RELEARN_AFTER:
        return None
    # 같은 날에는 한 번만 넣는다 (자료가 모자라 실패해도 날마다 다시 시도한다)
    key = f"relearn:{source}:{now.date().isoformat()}"
    if session.scalar(select(AnalyticsJob.id).where(AnalyticsJob.idempotency_key == key)) is None:
        add_job(session, "issue_playbook", {"data_source": source}, key)
        session.commit()
    return key


def _listed_shares(session: Session, body: ListedSharesIngestRequest, settings: Settings, _job_id: uuid.UUID) -> dict[str, Any]:
    run = ingest_listed_shares(session, get_provider(body.provider, settings, "market_bars"), body.max_months)
    return _ingestion_result(run) | {"end": run.params.get("end"), "caught_up": run.params["caught_up"]}


def _pattern_study(session: Session, body: PatternStudyRequest, settings: Settings, job_id: uuid.UUID) -> dict[str, Any]:
    record = run_study(session, job_id, body.data_source, body.horizons, body.split_date, PAPER_COSTS,
                       body.data_source in SYNTHETIC_SOURCES, SYNTHETIC_SOURCES)
    return {"resource": "pattern-studies", "id": str(record.id), "counts": record.summary["counts"]}


def _issue_playbook(session: Session, body: IssuePlaybookRequest, settings: Settings, job_id: uuid.UUID) -> dict[str, Any]:
    record = run_playbook(session, job_id, body.data_source, body.split_date, PAPER_COSTS, body.data_source in SYNTHETIC_SOURCES,
                          SYNTHETIC_SOURCES)
    return {"resource": "issue-playbooks", "id": str(record.id), "counts": record.summary["counts"]}


def _pick_backtest(session: Session, body: PickBacktestRequest, settings: Settings, job_id: uuid.UUID) -> dict[str, Any]:
    result = run_backtest(session, body.data_source, body.variants, body.start, body.split_date, PAPER_COSTS,
                          body.data_source in SYNTHETIC_SOURCES, SYNTHETIC_SOURCES)
    return {"resource": "jobs", "id": str(job_id), **result}


def _minute_bars(session: Session, body: MinuteBarsIngestRequest, settings: Settings, _job_id: uuid.UUID) -> dict[str, Any]:
    """오늘의 1분봉을 받고, 그 출처를 쓰는 단타 계좌를 이어서 돌린다. 수집이 실패해도 계좌는 돌려서 마감 정리를 놓치지 않는다."""
    provider = get_provider(body.provider, settings, "minute_bars")
    source = provider.info.source
    now = datetime.now(timezone.utc)
    day = now.astimezone(day_runner.KST).date()
    accounts = list_accounts(session)
    result: dict[str, Any] = {"resource": "ingestion/runs", "id": None, "status": "succeeded"}
    if is_session("XKRX", day):
        targets = body.instrument_ids or day_runner.collect_targets(
            session, accounts, source, source if provider.info.synthetic else MARKET_SOURCE, day)
        run = ingest_minute_bars(session, provider, targets, now)
        result = {"resource": "ingestion/runs", "id": str(run.id), "status": run.status, "instruments": len(targets),
                  "stored": run.rows_stored}
    else:
        result["skipped"] = "market is closed today"
    outcomes = []
    for account in accounts:
        if not day_runner.trades_with(account, source):
            continue
        try:
            outcome = run_strategy(session, account.id, PAPER_COSTS, SYNTHETIC_SOURCES, part=day_trade.NAME)
            outcomes.append({"account_id": str(account.id), "days": outcome.get("days"), "skipped": outcome.get("skipped")})
        except DomainError as exc:
            session.rollback()
            outcomes.append({"account_id": str(account.id), "error": exc.message})
    if any(d["final"] for o in outcomes for d in o.get("days") or []):
        take_snapshots(session, SYNTHETIC_SOURCES)
    if result["status"] == "failed":
        raise RetryableJobError(f"minute bars failed: {run.error}")
    return result | {"strategies": outcomes}


def _day_trade_backtest(session: Session, body: DayTradeBacktestRequest, settings: Settings, job_id: uuid.UUID) -> dict[str, Any]:
    try:
        rules = day_trade.DayTrade(**{"minute_source": body.minute_source, **body.rules})
    except (ValueError, TypeError, ArithmeticError) as exc:
        raise DomainError(f"invalid rules: {exc}") from exc
    result = day_runner.run_backtest(session, body.minute_source, body.daily_source, rules, body.initial_cash, PAPER_COSTS,
                                     body.start, body.end)
    return {"resource": "jobs", "id": str(job_id), "synthetic": body.minute_source in SYNTHETIC_SOURCES, **result}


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
    "ingest_listed_shares": JobKind(ListedSharesIngestRequest, _listed_shares),
    "issue_playbook": JobKind(IssuePlaybookRequest, _issue_playbook),
    "pick_backtest": JobKind(PickBacktestRequest, _pick_backtest),
    "ingest_minute_bars": JobKind(MinuteBarsIngestRequest, _minute_bars),
    "day_trade_backtest": JobKind(DayTradeBacktestRequest, _day_trade_backtest),
    "pattern_study": JobKind(PatternStudyRequest, _pattern_study),
}
