"""전 종목 규칙의 빠른 과거 검증 계산 테스트: 고르는 순서, 비용, 하락장 쉬기, 미래 정보 차단, 기간별 성적."""

from datetime import date, timedelta

import numpy as np
import pytest

from frontier_analytics.backtest.engine import CostModel
from frontier_analytics.paper_trading.market_pick import MarketPick
from frontier_analytics.paper_trading.pick_backtest import Market, _by_year, _span, rebalance_rows, select_stocks, simulate
from frontier_analytics.pattern_research.engine import SIGNAL_LAG, Panel

FREE = CostModel(commission_bps=0, slippage_bps=0, sell_tax_bps=0)
DAYS, STOCKS = 130, 12


def _market(growth=0.0, **signals):
    """평일만 있는 달력. n번째 종목의 거래대금이 클수록 앞 순위다. 모든 종목이 하루 growth씩 오른다."""
    days = [d for n in range(400) if (d := date(2024, 1, 1) + timedelta(days=n)).weekday() < 5][:DAYS]
    close = 1000 * (1 + growth) ** np.arange(DAYS)[:, None] * np.ones((1, STOCKS))
    opened = np.vstack([close[:1], close[:-1]])
    panel = Panel(opened, close, opened, close, np.ones(close.shape))
    turnover = np.tile(np.arange(STOCKS, 0, -1.0), (DAYS, 1))
    daily = {key: value for key, value in signals.items() if not key.startswith("disclosure:")}
    filings = {key: value for key, value in signals.items() if key.startswith("disclosure:")}
    return Market(days, panel, np.ones(close.shape, bool), turnover, daily, filings, [None] * DAYS, None)


def _flag(row, stock):
    matrix = np.zeros((DAYS, STOCKS), bool)
    matrix[row, stock] = True
    return matrix


def test_selection_avoids_prefers_and_follows_turnover():
    row = 30
    market = _market(**{"jump_up": _flag(row, 0), "calm": _flag(row, 5), "disclosure:contract": _flag(row + 1, 1),
                        "volatile": _flag(row - 3, 2)})
    assert list(select_stocks(market, MarketPick(size=5, avoid=[]), row)) == [0, 1, 2, 3, 4]
    rules = MarketPick(size=5, avoid=["jump_up", "disclosure:contract", "volatile"], prefer=["calm"])
    # 0번(급등)과 1번(사기 전날 아침까지 나온 공시)을 빼고 5번을 먼저. 사흘 전 신호인 2번은 avoid_days=1이라 남는다
    assert list(select_stocks(market, rules, row)) == [5, 2, 3, 4, 6]
    assert 2 not in select_stocks(market, MarketPick(size=5, avoid=["volatile"], avoid_days=5), row)


def test_more_preferred_conditions_come_first():
    row = 30
    both = _flag(row, 7)
    market = _market(calm=both | _flag(row, 3), year_high=both | _flag(row, 9))
    # 두 조건에 모두 걸린 7번이 맨 앞, 하나씩 걸린 3번과 9번은 거래대금 순, 나머지가 그 뒤
    assert list(select_stocks(market, MarketPick(size=5, avoid=[], prefer=["calm", "year_high"]), row)) == [7, 3, 9, 0, 1]


def test_selection_never_looks_past_the_morning_before_buying():
    row = 30
    market = _market(jump_up=_flag(row + 1, 0), **{"disclosure:contract": _flag(row + 2, 1)})
    assert list(select_stocks(market, MarketPick(size=5, avoid=["jump_up", "disclosure:contract"]), row)) == [0, 1, 2, 3, 4]


def test_curve_follows_prices_without_costs():
    market = _market(growth=0.01)
    outcome = simulate(market, MarketPick(size=5, avoid=[]), FREE, 10)
    rows = rebalance_rows(market.days, 10)
    start = rows[0] + SIGNAL_LAG
    assert outcome["start"] == start and outcome["periods"] == len(rows) and outcome["turnover"] == 0
    # 살 날 시가(전날 종가)부터 마지막 날 종가까지 하루 1%씩
    assert outcome["curve"][-1] == pytest.approx(1.01 ** (DAYS - start))
    assert (outcome["curve"][:start] == 1).all()


def test_costs_only_on_names_that_change():
    costs = CostModel(commission_bps=10, slippage_bps=0, sell_tax_bps=20)
    same = simulate(_market(), MarketPick(size=5, avoid=[]), costs, 10)
    # 처음에 다섯 종목을 사는 수수료 0.1%만 든다 (그 뒤로는 같은 종목)
    assert same["curve"][-1] == pytest.approx(1 / 1.001)
    rows = rebalance_rows(_market().days, 10)
    changing = np.zeros((DAYS, STOCKS), bool)
    changing[rows[1], 0] = True  # 둘째 달에 0번을 피해 5번으로 바꾼다
    swapped = simulate(_market(jump_up=changing), MarketPick(size=5, avoid=["jump_up"]), costs, 10)
    assert swapped["curve"][-1] < same["curve"][-1] and swapped["turnover"] > 0
    # 셋째 달에 다시 0번으로 돌아오므로 두 번 팔고 두 번 더 산다: 한 자리(1/5)에 (0.1% + 0.2%) + 0.1%씩 두 번
    assert swapped["curve"][-1] == pytest.approx(same["curve"][-1] * (1 - 0.003 / 5) ** 2 * (0.8 + 0.2 / 1.001) ** 2, rel=1e-6)


def test_cash_in_downtrend_stays_out():
    market = _market(growth=0.01)
    market.trend = ["bear"] * DAYS
    outcome = simulate(market, MarketPick(size=5, avoid=[], cash_in_downtrend=True), FREE, 10)
    assert outcome["resting"] == outcome["periods"] and (outcome["curve"] == 1).all()
    assert simulate(market, MarketPick(size=5, avoid=[]), FREE, 10)["curve"][-1] > 1.5


def test_halted_entry_leaves_the_slot_in_cash():
    market = _market(growth=0.01)
    first = rebalance_rows(market.days, 10)[0] + SIGNAL_LAG
    market.panel.open[first, 0] = np.nan
    outcome = simulate(market, MarketPick(size=5, avoid=[]), FREE, 10)
    full = simulate(_market(growth=0.01), MarketPick(size=5, avoid=[]), FREE, 10)
    assert outcome["curve"][first + 5] < full["curve"][first + 5]


def test_span_and_yearly_numbers():
    days = [date(2023, 12, 27) + timedelta(days=n) for n in range(40)]
    curve = np.concatenate([np.linspace(1, 1.2, 20), np.linspace(1.2, 0.9, 20)])
    span = _span(curve, days, 0, 39)
    assert span["return"] == pytest.approx(-0.1) and span["max_drawdown"] == pytest.approx(-0.25)
    assert _span(curve, days, 0, 10) is None
    by_year = _by_year(curve, days, 0)
    assert set(by_year) == {"2023", "2024"} and (1 + by_year["2023"]) * (1 + by_year["2024"]) == pytest.approx(0.9, abs=1e-5)
