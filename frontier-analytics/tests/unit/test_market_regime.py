"""시장 상태 규칙 테스트: 추세 구분, 자료 부족, 고변동성 우선, 미래 자료를 쓰지 않음, 상태별 수익률 합산."""

from decimal import Decimal as D

import pytest

from frontier_analytics.market_regime.rules import classify, returns_by_state


def path(changes, start=100.0):
    closes = [start]
    for change in changes:
        closes.append(closes[-1] * (1 + change))
    return [D(str(round(c, 6))) for c in closes]


def test_trend_and_missing_history():
    up, down = classify(path([0.002] * 99)), classify(path([-0.002] * 99))
    assert up[58] is None and up[59].state == "bull" and down[-1].state == "bear"
    assert up[-1].high_volatility is None and up[-1].volatility_percentile is None  # 비교할 변동성 이력이 부족하다
    # 오르다가 꺾여 종가만 평균 아래로 내려온 직후
    assert classify(path([0.002] * 80 + [-0.09]))[-1].state == "sideways"
    assert classify([]) == []


def test_high_volatility_overrides_trend():
    calm = [0.003, -0.001] * 100
    last = classify(path(calm + [0.05, -0.04] * 5))[-1]
    assert last.trend == "bull" and last.high_volatility is True and last.state == "high_volatility"
    # 급변이 지나고 충분히 잠잠해지면 원래 상태로 돌아온다
    assert classify(path(calm + [0.05, -0.04] * 5 + calm[:60]))[-1].high_volatility is False


def test_past_judgement_does_not_change_with_future_data():
    closes = path([0.003, -0.001] * 100 + [0.05, -0.04] * 5)
    assert classify(closes)[:200] == classify(closes[:200])


def test_returns_are_grouped_by_previous_day_state():
    closes = path([0.01] * 70)
    dates = [f"d{i}" for i in range(71)]
    equity = [(d, c * 2) for d, c in zip(dates, closes)]
    flat = [(d, D(100)) for d in dates]
    result = returns_by_state(dates, closes, equity, flat)
    assert {k: v["days"] for k, v in result.items()} == {"unknown": 59, "bull": 11}
    assert result["bull"]["return"] == pytest.approx(1.01**11 - 1, abs=1e-4) and result["bull"]["benchmark_return"] == 0
