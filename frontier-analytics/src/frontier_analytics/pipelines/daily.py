"""일일 파이프라인: 최근 일봉 수집 → 수집된 데이터로 전략 계좌 실행 → 모든 모의 계좌 평가액 기록.

한 작업 안에서 순서대로 실행하므로 수집이 끝나기 전에 전략이 돌지 않는다. 수집이 실패한 종목이 들어 있는 계좌는 건너뛴다.
수집(upsert)·전략 주문(기준일별 멱등 키)·평가액(날짜별 upsert) 모두 재실행해도 중복되지 않아 재시도할 수 있다.
"""

from collections.abc import Iterable
from datetime import datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from frontier_analytics.collectors.batch import ingest_daily_bars
from frontier_analytics.errors import DomainError, UpstreamError
from frontier_analytics.events.detector import Thresholds
from frontier_analytics.instruments.models import Instrument
from frontier_analytics.instruments.schemas import EXCHANGE_CURRENCY
from frontier_analytics.paper_trading.models import PaperAccount
from frontier_analytics.paper_trading.service import PAPER_COSTS, list_accounts
from frontier_analytics.paper_trading.snapshots import MARKET_BENCHMARKS, take_snapshots
from frontier_analytics.paper_trading.strategy_runner import run_strategy
from frontier_analytics.providers.base import MarketDataProvider

LOCAL_TZ = ZoneInfo("Asia/Seoul")
_FAILED_CODES = {"unknown_instrument", "provider_error"}


def with_benchmarks(targets: list[str], known: Iterable[str]) -> list[str]:
    """수집 대상 시장의 기준 ETF를 더한다. 종목 마스터에 없으면 넣지 않는다."""
    currencies = {EXCHANGE_CURRENCY.get(t.partition(":")[0]) for t in targets}
    extra = {b for c, b in MARKET_BENCHMARKS.items() if c in currencies} & set(known)
    return sorted({*targets, *extra})


def uses_source(account: PaperAccount, source: str, synthetic: bool) -> bool:
    """이 공급자 출처의 데이터로 실행할 수 있는 전략 계좌인지. 합성 데이터는 허용한 계좌에만 쓴다."""
    if not account.strategy or not account.instrument_ids:
        return False
    if synthetic and not account.allow_synthetic:
        return False
    return account.data_source in (None, source)


def failed_instruments(issues: Iterable[dict[str, Any]]) -> set[str]:
    return {i["instrument_id"] for i in issues if i.get("code") in _FAILED_CODES}


def run_daily(
    session: Session,
    provider: MarketDataProvider,
    instrument_ids: list[str],
    lookback_days: int,
    run_strategies: bool,
    thresholds: Thresholds | None,
    synthetic_sources: tuple[str, ...],
    now: datetime | None = None,
) -> dict[str, Any]:
    """instrument_ids가 비어 있으면 대상 전략 계좌들의 종목을 모두 수집한다."""
    now = now or datetime.now(timezone.utc)
    info = provider.info
    accounts = [a for a in list_accounts(session) if uses_source(a, info.source, info.synthetic)]
    targets = sorted(set(instrument_ids) or {i for a in accounts for i in a.instrument_ids})
    if not targets:
        raise DomainError("no instruments to ingest: pass instrument_ids or create strategy accounts")

    if not info.synthetic:
        targets = with_benchmarks(targets, session.scalars(
            select(Instrument.instrument_id).where(Instrument.instrument_id.in_(MARKET_BENCHMARKS.values()))))
    end = now.astimezone(LOCAL_TZ).date()
    run = ingest_daily_bars(session, provider, targets, end - timedelta(days=lookback_days), end, thresholds,
                            synthetic_sources)
    if run.status == "failed":
        # 공급자 장애일 수 있으므로 작업 전체를 재시도한다.
        raise UpstreamError(f"ingestion run {run.id} failed: {run.error}")

    usable = set(targets) - failed_instruments(run.issues)
    strategies = []
    for account in accounts if run_strategies else []:
        missing = sorted(set(account.instrument_ids) - usable)
        if missing:
            strategies.append({"account_id": str(account.id), "skipped": f"no fresh data: {', '.join(missing)}"})
            continue
        try:
            outcome = run_strategy(session, account.id, PAPER_COSTS, synthetic_sources, now)
            summary = {"account_id": str(account.id), "orders": outcome["orders"]}
            if "warnings" in outcome:
                summary["warnings"] = outcome["warnings"]
            strategies.append(summary)
        except DomainError as exc:
            # 계좌 하나의 설정 오류가 다른 계좌를 막지 않는다.
            session.rollback()
            strategies.append({"account_id": str(account.id), "error": exc.message})
    return {
        "ingestion_run_id": str(run.id), "ingestion_status": run.status, "strategies": strategies,
        "snapshots": take_snapshots(session, synthetic_sources, now),
    }
