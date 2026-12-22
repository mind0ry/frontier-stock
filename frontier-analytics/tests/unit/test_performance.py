"""성과 평가 지표 단위 테스트: 부분 청산 원가, 비용 반영 손익, 승률·기대수익·손익비, 초과수익, 청산이 없을 때."""

from decimal import Decimal as D

import pytest

from frontier_analytics.evaluation.performance import Fill, closed_trades, relative_metrics, trade_metrics


def test_partial_close_uses_average_cost_and_fees():
    fills = [
        Fill("A", "buy", 10, D(100), fee=D(10)),  # 원가 1010
        Fill("A", "buy", 10, D(120), fee=D(10)),  # 누적 원가 2220, 단가 111
        Fill("A", "sell", 5, D(130), fee=D(5), tax=D(5)),  # 650 - 10 - 555 = 85
    ]
    assert closed_trades(fills) == [{"pnl": D(85), "return": D(85) / D(555)}]


def test_win_rate_expectancy_and_profit_factor():
    fills = [
        Fill("A", "buy", 1, D(100)), Fill("B", "buy", 1, D(100)),
        Fill("A", "sell", 1, D(130)), Fill("B", "sell", 1, D(90)),
    ]
    m = trade_metrics(fills)
    assert (m["closed_trades"], m["win_rate"], m["profit_factor"]) == (2, 0.5, 3.0)
    assert D(m["expectancy"]) == D(10) and m["expectancy_return"] == 0.1 and D(m["realized_pnl"]) == D(20)


def test_no_closed_trades_is_undefined_not_zero():
    m = trade_metrics([Fill("A", "buy", 1, D(100))])
    assert m["closed_trades"] == 0 and m["win_rate"] is None and m["expectancy"] is None
    assert trade_metrics([Fill("A", "buy", 1, D(1)), Fill("A", "sell", 1, D(2))])["profit_factor"] is None


def test_oversell_is_rejected():
    with pytest.raises(ValueError):
        closed_trades([Fill("A", "sell", 1, D(1))])


def test_relative_metrics():
    ours = [("d1", D(100)), ("d2", D(110)), ("d3", D(121))]
    base = [("d1", D(100)), ("d2", D(100)), ("d3", D(105))]
    m = relative_metrics(ours, base, D(100))
    assert m["excess_return"] == 0.16 and m["information_ratio"] > 0
    same = relative_metrics(ours, ours, D(100))
    assert same["excess_return"] == 0 and same["information_ratio"] is None
    with pytest.raises(ValueError):
        relative_metrics(ours, base[1:], D(100))
