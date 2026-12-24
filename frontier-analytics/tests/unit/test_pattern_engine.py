"""조건별 모의 매매 연구 계산 테스트: 심어 둔 효과 찾기, 무작위 시장의 오탐, 미래 정보 차단, 통계 함수."""

import numpy as np
import pytest

from frontier_analytics.pattern_research.engine import (
    SIGNAL_LAG,
    Panel,
    lag,
    excess_returns,
    price_signals,
    student_tail,
    study,
    universe,
)

DAYS, STOCKS, SPLIT = 1000, 260, 600


def _market(seed: int, drift_after_jump: float = 0.0) -> Panel:
    """무작위 시장. 8% 넘게 오른 종목은 살 수 있는 날부터 5일 동안 하루 drift만큼 더 움직이게 심을 수 있다."""
    rng = np.random.default_rng(seed)
    steps = rng.normal(0, 0.02, (DAYS, STOCKS)) + rng.normal(0, 0.01, (DAYS, 1))
    jumps = rng.random((DAYS, STOCKS)) < 0.01
    steps[jumps] += 0.13
    for day, stock in zip(*np.nonzero(jumps)):
        steps[day + SIGNAL_LAG + 1:day + SIGNAL_LAG + 6, stock] += drift_after_jump
    close = 10000 * np.exp(np.cumsum(steps, axis=0))
    opened = np.vstack([close[:1], close[:-1]])
    volume = rng.integers(200_000, 400_000, close.shape).astype(float)
    return Panel(opened, np.maximum(opened, close) * 1.001, np.minimum(opened, close) * 0.999, close, volume)


def _run(panel: Panel, horizons=(5,)) -> dict:
    eligible, large = universe(panel)
    signals = {k: lag(v, SIGNAL_LAG) for k, v in price_signals(panel, eligible).items()}
    results = study(panel, signals, lag(eligible, SIGNAL_LAG), lag(large, SIGNAL_LAG), list(horizons), SPLIT, 0.0031)
    return {(r["signal"], r["group"], r["horizon"]): r for r in results}


@pytest.mark.parametrize(("drift", "direction"), [(0.01, "up"), (-0.01, "down")])
def test_finds_planted_effect(drift, direction):
    found = _run(_market(1, drift))["jump_up", "all", 5]
    assert (found["status"], found["direction"]) == ("confirmed", direction)
    assert abs(found["holdout"]["mean"]) == pytest.approx(0.04, abs=0.015)
    assert (found["net_return"] is not None) == (direction == "up")


def test_random_markets_rarely_confirm_anything():
    confirmed = sum(any(r["status"] == "confirmed" for r in _run(_market(seed), (5, 20)).values()) for seed in range(2, 12))
    assert confirmed <= 2  # 시장 하나에서 하나라도 잘못 확인할 확률은 약 5%로 설계했다


def test_signals_ignore_the_future():
    panel = _market(3, 0.01)
    eligible, _ = universe(panel)
    before = price_signals(panel, eligible)
    cut = 500
    for name in ("open", "high", "low", "close", "volume"):
        getattr(panel, name)[cut:] *= 3
    after_eligible, _ = universe(panel)
    after = price_signals(panel, after_eligible)
    assert (eligible[:cut] == after_eligible[:cut]).all()
    assert all((before[k][:cut] == after[k][:cut]).all() for k in before)


def test_delisted_stock_keeps_its_last_price():
    ones = np.ones((10, 2)) * 100.0
    panel = Panel(ones.copy(), ones + 1, ones - 1, ones.copy(), ones * 0 + 10)
    for values in (panel.open, panel.high, panel.low, panel.close):
        values[5:, 0] = np.nan
    panel.close[4, 0] = 40.0
    result = excess_returns(panel, ~np.isnan(panel.open), 3)
    assert result[4, 0] == pytest.approx(-0.6 - (-0.6 + 0) / 2)


def test_student_tail_matches_known_values():
    assert student_tail(2.042, 30) == pytest.approx(0.025, abs=1e-4)
    assert student_tail(-1.812, 10) == pytest.approx(0.95, abs=1e-3)


def test_financial_kinds_compare_with_the_same_period_last_year():
    from frontier_analytics.pattern_research.service import financial_kinds

    def kinds(profit, before, sales="100", sales_before="100"):
        return financial_kinds({"operating_income": profit, "revenue": sales}, {"operating_income": before, "revenue": sales_before})

    assert kinds("130", "100") == ["profit_up"] and kinds("129", "100") == [] and kinds("70", "100") == ["profit_down"]
    assert kinds("0", "100") == ["turn_loss"] and kinds("5", "-10") == ["turn_profit"] and kinds("-5", "-10") == []
    assert kinds("100", "100", "120") == ["sales_up"] and kinds("100", "100", "80") == ["sales_down"]
    # 전년 값이 없거나 숫자가 아니면 판단하지 않는다
    assert financial_kinds({"operating_income": "100"}, {}) == [] and kinds("abc", "100") == [] and kinds("100", "NaN") == []


def test_net_return_charges_cheap_stocks_more():
    panel = _market(1, 0.01)
    flat = _run(panel)["jump_up", "all", 5]
    panel.slippage = np.full(panel.open.shape, 0.002)
    eligible, large = universe(panel)
    signals = {"jump_up": lag(price_signals(panel, eligible)["jump_up"], SIGNAL_LAG)}
    years = np.repeat([2021, 2022, 2023, 2024], DAYS // 4)
    result = study(panel, signals, lag(eligible, SIGNAL_LAG), lag(large, SIGNAL_LAG), [5], SPLIT, 0.0021, years)[0]
    assert flat["net_return"] == pytest.approx(flat["holdout"]["mean"] - 0.0031)
    assert result["net_return"] == pytest.approx(result["holdout"]["mean"] - 0.0021 - 2 * 0.002)
    # 심어 둔 효과는 해마다 나타난다
    assert set(result["by_year"]) == {"2021", "2022", "2023", "2024"} and min(result["by_year"].values()) > 0.02


def test_slippage_is_at_least_one_tick():
    from decimal import Decimal

    from frontier_analytics.backtest.ticks import slippage, slippage_rates

    base, prices = Decimal("0.0005"), [1000, 1999, 2000, 3000, 10_000, 60_000, 300_000, 1_500_000]
    expected = [0.001, 1 / 1999, 0.0025, 5 / 3000, 0.001, 100 / 60_000, 500 / 300_000, 1000 / 1_500_000]
    assert [float(slippage(Decimal(p), base, True)) for p in prices] == pytest.approx([max(e, 0.0005) for e in expected])
    assert slippage_rates(np.array([*prices, np.nan], float), 0.0005) == pytest.approx([max(e, 0.0005) for e in expected] + [0.0005])
    assert slippage(Decimal(3000), base, False) == base and slippage(Decimal(3000), Decimal(0), True) == 0
