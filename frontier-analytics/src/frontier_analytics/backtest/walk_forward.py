"""워크포워드 검증 (순수 함수): 학습 구간에서 파라미터를 고르고, 바로 뒤의 미사용(검증) 구간에서 성과를 잰 뒤 창을 굴린다.

과적합 통제 정보: 시도한 파라미터 조합 수(trials)와 그 효과를 뺀 디플레이티드 샤프, 학습 대비 검증 성과 저하, 검증 구간에서 벤치마크를 이긴 비율.
검증 구간 백테스트는 학습 구간 끝부분을 지표 워밍업에만 쓰고 매매는 검증 시작일부터 한다(미래 정보 차단).
"""

import itertools
from collections.abc import Sequence
from datetime import datetime
from decimal import Decimal
from typing import Any

from frontier_analytics.backtest.dividends import Dividend
from frontier_analytics.backtest.engine import CostModel, run_backtest
from frontier_analytics.evaluation.significance import daily_sharpe, expected_max_sharpe, probabilistic_sharpe, returns
from frontier_analytics.strategy_engine.base import Bar, BuyAndHold, build_strategy

MAX_TRIALS = 50
OBJECTIVES = ("sharpe", "total_return")


def expand_grid(name: str, grid: dict[str, list[Any]]) -> list[dict[str, Any]]:
    """파라미터 후보 목록의 곱집합. 전략 생성이 실패하는 조합(예: short >= long)은 뺀다."""
    keys = sorted(grid)
    combos = []
    for values in itertools.product(*(grid[k] for k in keys)):
        params = dict(zip(keys, values))
        try:
            build_strategy(name, params)
        except (ValueError, TypeError):
            continue
        combos.append(params)
    if not combos:
        raise ValueError("parameter grid has no valid combination")
    if len(combos) > MAX_TRIALS:
        raise ValueError(f"too many combinations: {len(combos)} > {MAX_TRIALS}")
    return combos


def _score(metrics: dict, objective: str) -> float:
    return float(metrics.get(objective, 0.0) or 0.0)


def walk_forward(
    bars: Sequence[Bar],
    strategy_name: str,
    grid: dict[str, list[Any]],
    train_bars: int,
    test_bars: int,
    initial_cash: Decimal,
    costs: CostModel = CostModel(),
    objective: str = "sharpe",
    dividends: Sequence[Dividend] = (),
    disclosures: Sequence[datetime] = (),
) -> dict[str, Any]:
    if objective not in OBJECTIVES:
        raise ValueError(f"objective must be one of {OBJECTIVES}")
    if train_bars < 20 or test_bars < 5:
        raise ValueError("train_bars >= 20 and test_bars >= 5 required")
    bars = sorted(bars, key=lambda b: b.trade_date)
    combos = expand_grid(strategy_name, grid)
    if len(bars) < train_bars + test_bars:
        raise ValueError(f"need at least {train_bars + test_bars} bars, got {len(bars)}")

    windows: list[dict[str, Any]] = []
    oos_returns: list[float] = []
    start = 0
    while start + train_bars + test_bars <= len(bars):
        train = bars[start : start + train_bars]
        best_params, best_score = None, float("-inf")
        best_returns: list[float] = []
        trial_sharpes = []
        for params in combos:
            trial = run_backtest(train, build_strategy(strategy_name, params), initial_cash, costs,
                                 dividends=dividends, disclosures=disclosures)
            daily = returns([float(v) for _, v in trial.equity])
            trial_sharpes.append(daily_sharpe(daily))
            score = _score(trial.metrics, objective)
            if score > best_score:
                best_params, best_score, best_returns = params, score, daily
        # 검증: 학습 구간 전체를 워밍업으로 붙이고 검증 시작일부터 매매
        segment = bars[start : start + train_bars + test_bars]
        test = run_backtest(segment, build_strategy(strategy_name, best_params), initial_cash, costs,
                            start_index=train_bars, dividends=dividends, disclosures=disclosures)
        bench = run_backtest(segment, BuyAndHold(), initial_cash, costs, start_index=train_bars, dividends=dividends)
        oos_returns += returns([float(initial_cash), *(float(v) for _, v in test.equity)])
        windows.append({
            "train_start": train[0].trade_date,
            "train_end": train[-1].trade_date,
            "test_start": segment[train_bars].trade_date,
            "test_end": segment[-1].trade_date,
            "best_params": best_params,
            "train_score": round(best_score, 6),
            "test_score": round(_score(test.metrics, objective), 6),
            "test_return": test.metrics.get("total_return", 0.0),
            "benchmark_return": bench.metrics.get("total_return", 0.0),
            "test_max_drawdown": test.metrics.get("max_drawdown", 0.0),
            # 여러 조합을 시도한 효과를 빼고도 학습 성과가 0보다 클 확률
            "train_deflated_sharpe": probabilistic_sharpe(best_returns, expected_max_sharpe(trial_sharpes)),
            "test_trades": test.metrics.get("trades", 0),
        })
        start += test_bars

    compounded = 1.0
    bench_compounded = 1.0
    for w in windows:
        compounded *= 1 + w["test_return"]
        bench_compounded *= 1 + w["benchmark_return"]
    n = len(windows)
    summary = {
        "objective": objective,
        "trials": len(combos),
        "windows": n,
        "oos_compounded_return": round(compounded - 1, 6),
        "benchmark_compounded_return": round(bench_compounded - 1, 6),
        "mean_train_score": round(sum(w["train_score"] for w in windows) / n, 6),
        "mean_test_score": round(sum(w["test_score"] for w in windows) / n, 6),
        "windows_beating_benchmark": sum(w["test_return"] > w["benchmark_return"] for w in windows),
        "param_stability": len({tuple(sorted(w["best_params"].items())) for w in windows}),
    }
    deflated = [w["train_deflated_sharpe"] for w in windows if w["train_deflated_sharpe"] is not None]
    summary["mean_train_deflated_sharpe"] = round(sum(deflated) / len(deflated), 4) if deflated else None
    # 검증 구간 전체의 진짜 샤프가 0보다 클 확률 (검증 구간은 선택에 쓰지 않았으므로 시도 횟수 보정이 필요 없다)
    summary["oos_probabilistic_sharpe"] = probabilistic_sharpe(oos_returns)
    summary["score_degradation"] = round(summary["mean_train_score"] - summary["mean_test_score"], 6)
    return {"summary": summary, "windows": windows}
