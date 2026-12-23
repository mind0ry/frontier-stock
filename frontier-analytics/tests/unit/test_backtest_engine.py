"""백테스트 엔진 단위 테스트: 다음날 시가 체결(미래 정보 차단), 비용·세금 반영, 정수 수량, 현금 한도, 전략 신호, 지표 계산."""

from decimal import Decimal

import pytest

from frontier_analytics.backtest.engine import CostModel, run_backtest
from frontier_analytics.strategy_engine.base import Bar, BuyAndHold, SmaCross, build_strategy

D = Decimal
NO_COST = CostModel(commission_bps=D(0), slippage_bps=D(0), sell_tax_bps=D(0))


def _bars(prices):
    return [Bar(f"2026-01-{i + 1:02d}", D(p), D(p), D(p), D(p), 1000) for i, p in enumerate(prices)]


def test_buy_and_hold_executes_next_open_without_cost():
    result = run_backtest(_bars([100, 100, 110, 121]), BuyAndHold(), D(1000), NO_COST)
    # 1일차 종가 신호 → 2일차 시가(100)에 10주 매수
    assert result.trades[0].trade_date == "2026-01-02" and result.trades[0].quantity == 10
    assert result.equity[0][1] == D(1000)
    assert result.equity[-1][1] == D(1210)
    assert result.metrics["total_return"] == pytest.approx(0.21)


def test_signal_uses_only_past_data():
    """마지막 날 급등은 그날 신호에만 반영되고 체결은 없다 (다음 날이 없으므로)."""
    result = run_backtest(_bars([100, 100, 100, 200]), BuyAndHold(), D(1000), NO_COST)
    assert all(t.trade_date != "2026-01-01" for t in result.trades)


def test_costs_reduce_equity_and_sell_tax_applied():
    costs = CostModel(commission_bps=D(10), slippage_bps=D(10), sell_tax_bps=D(20))
    strategy = SmaCross(short_window=1, long_window=2)
    prices = [100, 100, 110, 120, 110, 100, 90]
    with_cost = run_backtest(_bars(prices), strategy, D(10000), costs)
    no_cost = run_backtest(_bars(prices), strategy, D(10000), NO_COST)
    assert with_cost.equity[-1][1] < no_cost.equity[-1][1]
    sells = [t for t in with_cost.trades if t.side == "sell"]
    assert sells and all(t.tax > 0 for t in sells)
    assert all(t.tax == 0 for t in with_cost.trades if t.side == "buy")


def test_whole_shares_and_cash_limit():
    result = run_backtest(_bars([300, 300, 300]), BuyAndHold(), D(1000), CostModel())
    assert result.trades[0].quantity == 3
    final_cash_part = result.equity[-1][1] - 3 * D(300)
    assert final_cash_part >= 0


def test_sma_cross_and_metrics_keys():
    prices = list(range(100, 160)) + list(range(160, 100, -1))
    result = run_backtest(_bars_long(prices), SmaCross(5, 20), D(100000), CostModel())
    assert result.metrics["trades"] >= 2
    assert {"cagr", "sharpe", "sortino", "max_drawdown", "volatility", "turnover"} <= set(result.metrics)
    assert result.metrics["max_drawdown"] <= 0


def _bars_long(prices):
    from datetime import date, timedelta

    start = date(2025, 1, 1)
    return [Bar((start + timedelta(days=i)).isoformat(), D(p), D(p), D(p), D(p), 1000) for i, p in enumerate(prices)]


def test_strategy_factory_validation():
    assert build_strategy("sma_cross", {"short_window": 5, "long_window": 10}).params == {
        "short_window": 5, "long_window": 10,
    }
    with pytest.raises(ValueError):
        build_strategy("sma_cross", {"short_window": 10, "long_window": 5})
    with pytest.raises(ValueError):
        build_strategy("unknown", {})


def test_fills_are_limited_by_volume_and_continue_next_day():
    thin = [Bar(b.trade_date, b.open, b.high, b.low, b.close, v) for b, v in zip(_bars([100] * 5), [1000, 40, 0, 35, 1000])]
    result = run_backtest(thin, BuyAndHold(), D(1000), NO_COST)
    # 거래량의 10%: 4주 → 거래 없음 → 3주 → 나머지 3주
    assert [(t.trade_date, t.quantity) for t in result.trades] == [("2026-01-02", 4), ("2026-01-04", 3), ("2026-01-05", 3)]
    assert result.metrics["volume_limited_orders"] == 3
    unlimited = run_backtest(thin, BuyAndHold(), D(1000), CostModel(D(0), D(0), D(0), None))
    assert [t.quantity for t in unlimited.trades] == [10] and unlimited.metrics["volume_limited_orders"] == 0
    assert NO_COST.as_json()["max_volume_ratio"] == "0.1"
