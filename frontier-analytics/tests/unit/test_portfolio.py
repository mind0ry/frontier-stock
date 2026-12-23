"""다종목 포트폴리오 백테스트 단위 테스트: 동일 비중 배분, 다음날 체결, 리밸런싱 주기, 일봉이 빠진 날 처리, 벤치마크."""

from datetime import date, timedelta
from decimal import Decimal

import pytest

from frontier_analytics.backtest.engine import CostModel
from frontier_analytics.backtest.portfolio import portfolio_with_benchmark, run_portfolio_backtest
from frontier_analytics.strategy_engine.base import Bar, BuyAndHold, SmaCross

D = Decimal
NO_COST = CostModel(commission_bps=D(0), slippage_bps=D(0), sell_tax_bps=D(0))


def _bars(prices, skip=()):
    start = date(2025, 1, 1)
    return [Bar((start + timedelta(days=i)).isoformat(), D(p), D(p), D(p), D(p), 1000)
            for i, p in enumerate(prices) if i not in skip]


def test_equal_weight_buy_and_hold():
    result = run_portfolio_backtest({"A": _bars([100] * 5), "B": _bars([50] * 5)}, BuyAndHold(), D(1000), NO_COST)
    first_day = [t for t in result["trades"] if t["date"] == "2025-01-02"]
    assert {t["instrument_id"]: t["quantity"] for t in first_day} == {"A": 5, "B": 10}
    assert result["equity"][-1][1] == D(1000)


def test_rebalance_every_limits_trading():
    prices = [100, 110, 90, 120, 80, 130, 70, 140]
    daily = run_portfolio_backtest({"A": _bars(prices), "B": _bars(prices[::-1])}, SmaCross(1, 2), D(10000), NO_COST, 1)
    weekly = run_portfolio_backtest({"A": _bars(prices), "B": _bars(prices[::-1])}, SmaCross(1, 2), D(10000), NO_COST, 4)
    assert len(weekly["trades"]) < len(daily["trades"])


def test_missing_bar_day_is_not_traded():
    result = run_portfolio_backtest({"A": _bars([100] * 5), "B": _bars([50] * 5, skip={1})}, BuyAndHold(), D(1000), NO_COST)
    assert not [t for t in result["trades"] if t["instrument_id"] == "B" and t["date"] == "2025-01-02"]
    assert len(result["equity"]) == 5


def test_benchmark_and_validation():
    out = portfolio_with_benchmark({"A": _bars([100, 101, 102]), "B": _bars([50, 49, 48])}, SmaCross(1, 2), D(1000))
    assert "total_return" in out["benchmark_metrics"]
    with pytest.raises(ValueError):
        run_portfolio_backtest({}, BuyAndHold(), D(1000))


def test_missing_bar_on_signal_day_does_not_liquidate():
    # B는 2일차 이후 하루 빠진다. 빠진 날이 신호일이어도 다음 날 보유분을 팔면 안 된다.
    result = run_portfolio_backtest({"A": _bars([100] * 6), "B": _bars([50] * 6, skip={2})}, BuyAndHold(), D(1000), NO_COST)
    assert [t["side"] for t in result["trades"]] == ["buy", "buy"]
    assert result["final_positions"] == {"A": 5, "B": 10}


def test_benchmark_buys_instrument_listed_after_first_day():
    out = run_portfolio_backtest(
        {"A": _bars([100] * 6), "B": _bars([50] * 6, skip={0, 1})}, BuyAndHold(), D(1000), NO_COST, rebalance_every=10**9
    )
    assert out["final_positions"] == {"A": 5, "B": 10}


def test_portfolio_reports_trade_and_relative_metrics():
    out = portfolio_with_benchmark({"A": _bars([100, 101, 102]), "B": _bars([50, 49, 48])}, BuyAndHold(), D(1000))
    assert out["metrics"]["excess_return"] == 0 and out["metrics"]["win_rate"] is None


def test_volume_limited_orders_finish_between_rebalances():
    """A가 조금씩만 팔려도 리밸런싱을 기다리지 않고 매도와, 그 현금으로 하는 B 매수를 끝낸다."""

    class Switch:
        name, version, params = "switch", "test", {}

        def target_weight(self, bars):
            falling = bars[0].close == 100  # A
            return D(1) if falling == (len(bars) < 4) else D(0)

    def bars(price, volumes):
        return [Bar(b.trade_date, b.open, b.high, b.low, b.close, v) for b, v in zip(_bars([price] * 9), volumes)]

    result = run_portfolio_backtest(
        {"A": bars(100, [1000] * 3 + [30] * 6), "B": bars(50, [1000] * 9)}, Switch(), D(1000), NO_COST, rebalance_every=4)
    # 5일차 신호(4일 주기): A 5주를 하루 3주씩 매도
    sells = [(t["date"], t["quantity"]) for t in result["trades"] if t["side"] == "sell"]
    assert sells == [("2025-01-06", 3), ("2025-01-07", 2)]
    assert result["final_positions"] == {"B": 10} and result["metrics"]["volume_limited_orders"] == 1
