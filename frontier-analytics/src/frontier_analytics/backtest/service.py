"""백테스트 실행 서비스: 저장된 일봉을 불러 전략과 벤치마크(매수 후 보유)를 같은 조건으로 실행하고 결과를 저장한다.

현재는 API 요청 안에서 동기 실행한다(일봉 단일 종목이라 수 초 이내 예상). 장기·다종목은 비동기 작업으로 전환한다.
"""

from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any

from sqlalchemy.orm import Session

from frontier_analytics.backtest.engine import BacktestResult, CostModel, run_backtest
from frontier_analytics.backtest.models import BacktestRun
from frontier_analytics.errors import DomainError, NotFound
from frontier_analytics.instruments.service import get_instrument
from frontier_analytics.storage.market_data import query_bars
from frontier_analytics.strategy_engine.base import Bar, BuyAndHold, build_strategy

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
    get_instrument(session, instrument_id)
    try:
        strategy = build_strategy(strategy_name, params)
    except (ValueError, TypeError) as exc:
        raise DomainError(f"invalid strategy: {exc}") from exc
    rows = query_bars(session, instrument_id, start=start, end=end, sources=[data_source], limit=100_000)
    if len(rows) < 2:
        raise NotFound(f"not enough bars for {instrument_id} from {data_source} in {start}..{end}")
    bars = [Bar(r.trade_date.isoformat(), r.open, r.high, r.low, r.close, r.volume) for r in rows]

    result = run_backtest(bars, strategy, initial_cash, costs)
    benchmark = run_backtest(bars, BuyAndHold(), initial_cash, costs)
    run = BacktestRun(
        strategy=strategy.name,
        strategy_version=strategy.version,
        params=strategy.params,
        instrument_id=instrument_id,
        start=start,
        end=end,
        data_source=data_source,
        synthetic=data_source in synthetic_sources,
        initial_cash=initial_cash,
        costs={k: str(v) for k, v in vars(costs).items()},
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
