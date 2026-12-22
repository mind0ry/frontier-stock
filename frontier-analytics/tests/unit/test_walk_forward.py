"""워크포워드 단위 테스트: 파라미터 곱집합·유효성·상한, 창 분할, 워밍업 후 검증 구간에서만 매매, 요약 지표."""

from datetime import date, timedelta
from decimal import Decimal

import pytest

from frontier_analytics.backtest.engine import CostModel, run_backtest
from frontier_analytics.backtest.walk_forward import MAX_TRIALS, expand_grid, walk_forward
from frontier_analytics.strategy_engine.base import Bar, BuyAndHold

D = Decimal


def _bars(n):
    start = date(2024, 1, 1)
    out = []
    for i in range(n):
        p = D(100 + (i % 40) - (20 if (i // 40) % 2 else 0))
        out.append(Bar((start + timedelta(days=i)).isoformat(), p, p, p, p, 1000))
    return out


def test_expand_grid_filters_invalid_and_caps():
    combos = expand_grid("sma_cross", {"short_window": [5, 50], "long_window": [20, 40]})
    assert combos == [{"long_window": 20, "short_window": 5}, {"long_window": 40, "short_window": 5}]
    with pytest.raises(ValueError):
        expand_grid("sma_cross", {"short_window": [50], "long_window": [20]})
    with pytest.raises(ValueError):
        expand_grid("sma_cross", {"short_window": list(range(1, 12)), "long_window": list(range(100, 106))})
    assert MAX_TRIALS == 50


def test_warmup_trades_only_after_start_index():
    result = run_backtest(_bars(30), BuyAndHold(), D(10000), CostModel(), start_index=20)
    assert len(result.equity) == 10
    assert result.trades and result.trades[0].trade_date == result.equity[0][0]


def test_walk_forward_windows_and_summary():
    out = walk_forward(_bars(300), "sma_cross", {"short_window": [5, 10], "long_window": [20, 30]},
                       train_bars=100, test_bars=50, initial_cash=D(100000))
    summary, windows = out["summary"], out["windows"]
    assert summary["windows"] == len(windows) == 4 and summary["trials"] == 4
    for w in windows:
        assert w["train_end"] < w["test_start"] <= w["test_end"]
    assert windows[1]["train_start"] > windows[0]["train_start"]
    assert {"oos_compounded_return", "score_degradation", "windows_beating_benchmark", "param_stability"} <= set(summary)


def test_walk_forward_requires_enough_bars():
    with pytest.raises(ValueError):
        walk_forward(_bars(50), "sma_cross", {"short_window": [5], "long_window": [20]}, 40, 20, D(1000))
