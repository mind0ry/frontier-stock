"""백테스트 실행 서비스: 저장된 일봉을 불러 전략과 벤치마크(매수 후 보유)를 같은 조건으로 실행하고 결과를 저장한다.

현재는 API 요청 안에서 동기 실행한다(일봉 단일 종목이라 수 초 이내 예상). 장기·다종목은 비동기 작업으로 전환한다.
"""

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from math import prod
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from frontier_analytics.backtest.dividends import Dividend
from frontier_analytics.backtest.engine import BacktestResult, CostModel, run_backtest
from frontier_analytics.backtest.models import BacktestRun
from frontier_analytics.backtest.portfolio import portfolio_with_benchmark
from frontier_analytics.backtest.walk_forward import expand_grid, walk_forward
from frontier_analytics.errors import DomainError, NotFound
from frontier_analytics.evaluation.performance import Fill, relative_metrics, trade_metrics
from frontier_analytics.fundamentals.dividends import CashDividend, market_day
from frontier_analytics.instruments.service import get_instrument
from frontier_analytics.market_regime.rules import returns_by_state
from frontier_analytics.news_intelligence.strategy_data import load_strategy_disclosures
from frontier_analytics.storage.adjustments import apply, load
from frontier_analytics.storage.market_data import query_bars
from frontier_analytics.strategy_engine.base import Bar, BuyAndHold, CapitalRaisePause, build_strategy

# 저장할 평가액 곡선 최대 점 수 (응답·DB 크기 제한, 초과 시 균등 간격으로 줄임)
MAX_EQUITY_POINTS = 1000


def _thin(points: list[tuple[str, Decimal]]) -> list[list[str]]:
    if len(points) > MAX_EQUITY_POINTS:
        step = len(points) / MAX_EQUITY_POINTS
        points = [points[int(i * step)] for i in range(MAX_EQUITY_POINTS - 1)] + [points[-1]]
    return [[d, format(v.quantize(Decimal("0.01")), "f")] for d, v in points]


def _trades(result: BacktestResult) -> list[dict[str, str | int]]:
    return [
        {"date": t.trade_date, "side": t.side, "quantity": t.quantity, "price": format(t.price.normalize(), "f"),
         "fee": format(t.fee.quantize(Decimal("0.01")), "f"), "tax": format(t.tax.quantize(Decimal("0.01")), "f")}
        for t in result.trades
    ]


def _load_bars(
    session: Session, instrument_id: str, start: date, end: date, source: str, synthetic: bool,
) -> tuple[list[Bar], int, list[Dividend]]:
    """분할을 반영한 일봉과 배당. 가격과 주당 배당금을 구간 마지막 날 단위로 맞춘다."""
    rows = query_bars(session, instrument_id, start=start, end=end, sources=[source], limit=100_000)
    if not rows:
        return [], 0, []
    adjustments = [a for a in load(session, instrument_id, source) if rows[0].trade_date < a.ex_date <= rows[-1].trade_date]
    bars = [Bar(r.trade_date.isoformat(), r.open, r.high, r.low, r.close, r.volume, r.available_at)
            for r in apply(rows, adjustments)]
    recorded = session.scalars(select(CashDividend).where(
        CashDividend.instrument_id == instrument_id, CashDividend.synthetic == synthetic,
        CashDividend.currency == rows[-1].currency, CashDividend.ex_date >= rows[0].trade_date,
        CashDividend.pay_date <= rows[-1].trade_date,
    ))
    dividends = [
        Dividend(item.ex_date.isoformat(),
                 max(item.pay_date, market_day(item.available_at, item.currency) + timedelta(days=1)).isoformat(),
                 item.amount_per_share * prod(a.ratio for a in adjustments if a.ex_date > item.ex_date))
        for item in recorded
    ]
    return bars, len(adjustments), dividends


def run_and_store(
    session: Session,
    instrument_id: str,
    strategy_name: str,
    params: dict[str, Any],
    start: date,
    end: date,
    data_source: str,
    initial_cash: Decimal,
    costs: CostModel,
    synthetic_sources: tuple[str, ...],
) -> BacktestRun:
    instrument = get_instrument(session, instrument_id)
    try:
        strategy = build_strategy(strategy_name, params)
    except (ValueError, TypeError) as exc:
        raise DomainError(f"invalid strategy: {exc}") from exc
    bars, adjusted, dividends = _load_bars(session, instrument_id, start, end, data_source, data_source in synthetic_sources)
    if len(bars) < 2:
        raise NotFound(f"not enough bars for {instrument_id} from {data_source} in {start}..{end}")

    disclosures = load_strategy_disclosures(session, instrument, bars, strategy, data_source, data_source in synthetic_sources)
    result = run_backtest(bars, strategy, initial_cash, costs, dividends=dividends, disclosures=disclosures.available_at)
    benchmark = run_backtest(bars, BuyAndHold(), initial_cash, costs, dividends=dividends)
    fills = [Fill(instrument_id, t.side, t.quantity, t.price, t.fee, t.tax) for t in result.trades]
    result.metrics["price_adjustments"] = adjusted
    if disclosures.warnings:
        result.metrics["warnings"] = list(disclosures.warnings)
    result.metrics |= trade_metrics(fills) | relative_metrics(result.equity, benchmark.equity, initial_cash)
    # 어떤 시장 상태에서 벌고 잃었는지 (상태는 이 종목의 전날까지의 가격으로 판정)
    result.metrics["by_regime"] = returns_by_state([d for d, _ in result.equity], [b.close for b in bars], result.equity, benchmark.equity)
    run = BacktestRun(
        kind="single",
        strategy=strategy.name,
        strategy_version=strategy.version,
        params=strategy.params,
        instrument_id=instrument_id,
        start=start,
        end=end,
        data_source=data_source,
        synthetic=data_source in synthetic_sources,
        initial_cash=initial_cash,
        costs=costs.as_json(),
        status="succeeded",
        metrics=result.metrics,
        benchmark_metrics=benchmark.metrics,
        equity=_thin(result.equity),
        trades=_trades(result),
        finished_at=datetime.now(timezone.utc),
    )
    session.add(run)
    session.commit()
    session.refresh(run)
    return run


def get_run(session: Session, run_id) -> BacktestRun:
    run = session.get(BacktestRun, run_id)
    if run is None:
        raise NotFound(f"backtest {run_id} not found")
    return run


def run_walk_forward_and_store(
    session: Session,
    instrument_id: str,
    strategy_name: str,
    grid: dict[str, list[Any]],
    start: date,
    end: date,
    data_source: str,
    train_bars: int,
    test_bars: int,
    objective: str,
    initial_cash: Decimal,
    costs: CostModel,
    synthetic_sources: tuple[str, ...],
) -> BacktestRun:
    """워크포워드 검증 실행·저장. metrics에 요약과 창별 결과를 담는다."""
    instrument = get_instrument(session, instrument_id)
    bars, adjusted, dividends = _load_bars(session, instrument_id, start, end, data_source, data_source in synthetic_sources)
    warnings, available_at = (), ()
    try:
        if strategy_name == CapitalRaisePause.name:
            # 가장 긴 대기 기간으로 자료를 준비해야 모든 후보를 같은 범위에서 비교할 수 있다.
            candidates = [CapitalRaisePause(**params) for params in expand_grid(strategy_name, grid)]
            longest = max(candidates, key=lambda candidate: candidate.pause_days)
            disclosures = load_strategy_disclosures(session, instrument, bars, longest, data_source, data_source in synthetic_sources)
            warnings, available_at = disclosures.warnings, disclosures.available_at
        result = walk_forward(bars, strategy_name, grid, train_bars, test_bars, initial_cash, costs, objective, dividends, available_at)
    except ValueError as exc:
        raise DomainError(str(exc)) from exc
    if warnings:
        result["summary"]["warnings"] = list(warnings)
    strategy = build_strategy(strategy_name, result["windows"][0]["best_params"])
    run = BacktestRun(
        kind="walk_forward",
        strategy=strategy.name,
        strategy_version=strategy.version,
        params={"grid": grid, "train_bars": train_bars, "test_bars": test_bars, "objective": objective},
        instrument_id=instrument_id,
        start=start,
        end=end,
        data_source=data_source,
        synthetic=data_source in synthetic_sources,
        initial_cash=initial_cash,
        costs=costs.as_json(),
        status="succeeded",
        metrics={**result["summary"], "price_adjustments": adjusted, "windows_detail": result["windows"]},
        benchmark_metrics={"compounded_return": result["summary"]["benchmark_compounded_return"]},
        equity=[],
        trades=[],
        finished_at=datetime.now(timezone.utc),
    )
    session.add(run)
    session.commit()
    session.refresh(run)
    return run


def run_portfolio_and_store(
    session: Session,
    instrument_ids: list[str],
    strategy_name: str,
    params: dict[str, Any],
    start: date,
    end: date,
    data_source: str,
    initial_cash: Decimal,
    costs: CostModel,
    rebalance_every: int,
    synthetic_sources: tuple[str, ...],
) -> BacktestRun:
    """다종목 동일 비중 백테스트 실행·저장 (벤치마크: 동일 비중 매수 후 보유)."""
    try:
        strategy = build_strategy(strategy_name, params)
    except (ValueError, TypeError) as exc:
        raise DomainError(f"invalid strategy: {exc}") from exc
    bars_by_instrument, dividends_by_instrument, adjustments = {}, {}, 0
    disclosures_by_instrument, warnings = {}, []
    for instrument_id in instrument_ids:
        instrument = get_instrument(session, instrument_id)
        bars, adjusted, dividends = _load_bars(session, instrument_id, start, end, data_source, data_source in synthetic_sources)
        if len(bars) < 2:
            raise NotFound(f"not enough bars for {instrument_id} from {data_source}")
        bars_by_instrument[instrument_id] = bars
        if dividends:
            dividends_by_instrument[instrument_id] = dividends
        disclosures = load_strategy_disclosures(session, instrument, bars, strategy, data_source, data_source in synthetic_sources)
        if disclosures.available_at:
            disclosures_by_instrument[instrument_id] = disclosures.available_at
        warnings.extend(disclosures.warnings)
        adjustments += adjusted
    result = portfolio_with_benchmark(bars_by_instrument, strategy, initial_cash, costs, rebalance_every,
                                      dividends_by_instrument, disclosures_by_instrument)
    if warnings:
        result["metrics"]["warnings"] = warnings
    run = BacktestRun(
        kind="portfolio",
        strategy=strategy.name,
        strategy_version=strategy.version,
        params={**strategy.params, "instrument_ids": instrument_ids, "rebalance_every": rebalance_every},
        # 종목 목록은 params에 있다 (컬럼 길이 40 제한)
        instrument_id=f"PORTFOLIO:{len(instrument_ids)}",
        start=start,
        end=end,
        data_source=data_source,
        synthetic=data_source in synthetic_sources,
        initial_cash=initial_cash,
        costs=costs.as_json(),
        status="succeeded",
        metrics={**result["metrics"], "price_adjustments": adjustments, "final_positions": result["final_positions"]},
        benchmark_metrics=result["benchmark_metrics"],
        equity=_thin(result["equity"]),
        trades=result["trades"][:2000],
        finished_at=datetime.now(timezone.utc),
    )
    session.add(run)
    session.commit()
    session.refresh(run)
    return run
