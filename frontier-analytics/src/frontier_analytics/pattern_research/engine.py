"""조건별 모의 매매 계산 (순수 함수, numpy). 행은 거래일, 열은 종목인 행렬을 쓴다.

- 신호는 '살 수 있는 날' 행에 둔다. 일봉은 다음 거래일 13시에 나오므로 가격 신호는 이틀 뒤 시가에 산다.
- 그날 시가에 사서 h거래일 뒤 시가에 판다. 결과는 같은 날 살 수 있었던 전 종목 평균과의 차이(초과수익)로 본다.
- 보유 기간이 겹치는 날은 서로 독립이 아니다. 거래일을 h일씩 끊은 묶음의 평균을 표본 하나로 센다.
- 앞 기간에서 방향을 정하고, 뒤 기간에서 같은 방향인지 한 번만 확인한다. 확인하는 규칙 수만큼 기준을 높인다.
"""

import math
from dataclasses import dataclass
from typing import Any

import numpy as np

SIGNAL_LAG = 2
WARMUP = 250
MIN_EVENTS = 100
MIN_BLOCKS = 20
MIN_YEAR_EVENTS = 30
SIGNIFICANCE = 0.05
LARGE_COUNT = 200
# 20일 평균 거래대금이 이보다 작은 종목은 실제로 사고팔기 어려워 뺀다 (원, 검증 전 가정)
MIN_TURNOVER = 500_000_000


@dataclass
class Panel:
    """분할을 반영한 가격. 거래가 없던 날은 NaN, 거래량은 0."""

    open: np.ndarray
    high: np.ndarray
    low: np.ndarray
    close: np.ndarray
    volume: np.ndarray
    # 그날 시가에 사거나 팔 때의 체결 손실 비율. 분할을 반영하기 전 가격의 호가 단위로 계산한다. 없으면 종목 구분 없이 같다고 본다
    slippage: np.ndarray | None = None


def _fill(values: np.ndarray) -> np.ndarray:
    """빈 날은 직전 값으로 채운다."""
    index = np.where(np.isnan(values), 0, np.arange(len(values))[:, None])
    return np.take_along_axis(values, np.maximum.accumulate(index, axis=0), axis=0)


def lag(values: np.ndarray, days: int) -> np.ndarray:
    result = np.full_like(values, False if values.dtype == bool else np.nan)
    result[days:] = values[:-days]
    return result


def rolling_mean(values: np.ndarray, window: int) -> np.ndarray:
    """그날을 포함한 최근 window일 평균 (앞부분은 NaN)."""
    total = np.cumsum(np.nan_to_num(values.astype(np.float64)), axis=0)
    result = np.full(values.shape, np.nan)
    result[window - 1:] = total[window - 1:]
    result[window:] -= total[:-window]
    return result / window


def _extreme(values: np.ndarray, window: int, pick: np.ufunc) -> np.ndarray:
    """직전 window일(그날 제외)의 최고 또는 최저."""
    result = np.full(values.shape, np.nan)
    for day in range(window, len(values)):
        result[day] = pick.reduce(values[day - window:day], axis=0)
    return result


def tail_masks(values: np.ndarray, eligible: np.ndarray, share: float) -> tuple[np.ndarray, np.ndarray]:
    """날마다 대상 종목 안에서 (하위 share, 상위 share)에 드는지."""
    masked = np.where(eligible, values, np.nan)
    low, high = np.zeros(values.shape, bool), np.zeros(values.shape, bool)
    for day in np.flatnonzero((~np.isnan(masked)).sum(axis=1) >= 1 / share):
        bottom, top = np.nanquantile(masked[day], [share, 1 - share])
        low[day], high[day] = masked[day] <= bottom, masked[day] >= top
    return low, high


def universe(panel: Panel) -> tuple[np.ndarray, np.ndarray]:
    """그날 장 마감까지의 자료로 정한 (대상 종목, 거래대금 상위 LARGE_COUNT종목)."""
    turnover = rolling_mean(np.nan_to_num(panel.close) * panel.volume, 20)
    age = np.cumsum(~np.isnan(panel.close), axis=0)
    eligible = ~np.isnan(panel.close) & (np.nan_to_num(turnover) >= MIN_TURNOVER) & (age > 60)
    ranked = np.where(eligible, turnover, -1.0)
    large = np.zeros(eligible.shape, bool)
    if ranked.shape[1] > LARGE_COUNT:
        cut = np.partition(ranked, -LARGE_COUNT, axis=1)[:, -LARGE_COUNT][:, None]
        large = eligible & (ranked >= cut)
    return eligible, large


SIGNALS = {
    "jump_up": "하루에 8% 이상 오른 종목",
    "jump_down": "하루에 8% 이상 내린 종목",
    "volume_up": "거래량이 20일 평균의 3배 이상이고 오른 종목",
    "volume_down": "거래량이 20일 평균의 3배 이상이고 내린 종목",
    "week_losers": "최근 5거래일 수익률이 하위 10%인 종목",
    "week_winners": "최근 5거래일 수익률이 상위 10%인 종목",
    "quarter_losers": "최근 60거래일 수익률이 하위 10%인 종목",
    "quarter_winners": "최근 60거래일 수익률이 상위 10%인 종목",
    "half_year_losers": "최근 120거래일 수익률이 하위 10%인 종목",
    "half_year_winners": "최근 120거래일 수익률이 상위 10%인 종목",
    "year_losers": "최근 20거래일을 뺀 그 앞 230거래일 수익률이 하위 10%인 종목",
    "year_winners": "최근 20거래일을 뺀 그 앞 230거래일 수익률이 상위 10%인 종목",
    "year_high": "종가가 직전 250거래일 최고 종가를 넘은 종목",
    "year_low": "종가가 직전 250거래일 최저 종가보다 낮아진 종목",
    "calm": "최근 20거래일 가격 변동이 하위 10%로 작은 종목",
    "volatile": "최근 20거래일 가격 변동이 상위 10%로 큰 종목",
}


def price_signals(panel: Panel, eligible: np.ndarray) -> dict[str, np.ndarray]:
    """그날 장 마감까지의 자료로 정한 신호."""
    close = _fill(panel.close)
    with np.errstate(invalid="ignore", divide="ignore"):
        daily = close / lag(close, 1) - 1
        week, quarter = close / lag(close, 5) - 1, close / lag(close, 60) - 1
        half_year, year = close / lag(close, 120) - 1, lag(close, 20) / lag(close, WARMUP) - 1
        multiple = panel.volume / lag(rolling_mean(panel.volume, 20), 1)
        spread = np.sqrt(np.maximum(rolling_mean(daily**2, 20) - rolling_mean(daily, 20) ** 2, 0))
        found = {
            "jump_up": daily >= 0.08, "jump_down": daily <= -0.08,
            "volume_up": (multiple >= 3) & (daily > 0), "volume_down": (multiple >= 3) & (daily < 0),
            "year_high": close > _extreme(close, WARMUP, np.maximum), "year_low": close < _extreme(close, WARMUP, np.minimum),
        }
    for values, low, high in ((week, "week_losers", "week_winners"), (quarter, "quarter_losers", "quarter_winners"),
                              (half_year, "half_year_losers", "half_year_winners"), (year, "year_losers", "year_winners"),
                              (spread, "calm", "volatile")):
        found[low], found[high] = tail_masks(values, eligible, 0.1)
    return {key: found[key] & eligible for key in SIGNALS}


def excess_returns(panel: Panel, buyable: np.ndarray, horizon: int) -> np.ndarray:
    """살 수 있는 날 시가에 사서 horizon거래일 뒤 시가에 판 수익률 - 같은 날 살 수 있었던 전 종목 평균. 비용은 빼지 않는다."""
    last = _fill(panel.close)
    # 팔 날에 거래가 없으면 직전 종가로 본다. 상장폐지 종목은 마지막 거래 가격이 남는다
    exit_price = np.where(np.isnan(panel.open), lag(last, 1), panel.open)
    result = np.full(panel.open.shape, np.nan)
    result[:-horizon] = exit_price[horizon:] / panel.open[:-horizon] - 1
    result[~buyable] = np.nan
    counts = (~np.isnan(result)).sum(axis=1)
    market = np.nansum(result, axis=1) / np.maximum(counts, 1)
    return result - market[:, None]


def student_tail(t: float, freedom: int) -> float:
    """자유도 freedom인 t분포에서 t보다 클 확률."""
    if t < 0:
        return 1 - student_tail(-t, freedom)
    # x = sqrt(n)·tan(a)로 바꾸면 cos(a)^(n-1)의 유한 구간 적분이 된다
    angle = np.linspace(math.atan(t / math.sqrt(freedom)), math.pi / 2, 4001)
    scale = math.exp(math.lgamma((freedom + 1) / 2) - math.lgamma(freedom / 2)) / math.sqrt(math.pi)
    return float(min(1.0, scale * np.trapezoid(np.cos(angle) ** (freedom - 1), angle)))


def measure(excess: np.ndarray, picked: np.ndarray, start: int, end: int, horizon: int) -> dict[str, Any] | None:
    """[start, end)에 산 거래. 표본이 모자라면 None."""
    values = np.where(picked[start:end], excess[start:end], np.nan)
    counts = (~np.isnan(values)).sum(axis=1)
    days = np.flatnonzero(counts)
    if counts.sum() < MIN_EVENTS:
        return None
    daily = np.nansum(values[days], axis=1) / counts[days]
    blocks = days // horizon
    means = np.array([daily[blocks == b].mean() for b in np.unique(blocks)])
    if len(means) < MIN_BLOCKS or not (deviation := means.std(ddof=1)):
        return None
    traded = values[~np.isnan(values)]
    return {"events": int(counts.sum()), "blocks": len(means), "mean": float(means.mean()),
            "t": float(means.mean() / (deviation / math.sqrt(len(means)))), "win_rate": float((traded > 0).mean())}


def yearly(excess: np.ndarray, picked: np.ndarray, years: np.ndarray) -> dict[str, float]:
    """해마다의 평균 초과수익 (날마다 평균을 낸 뒤 그해 평균). 사례가 MIN_YEAR_EVENTS보다 적은 해는 뺀다."""
    values = np.where(picked, excess, np.nan)
    counts = (~np.isnan(values)).sum(axis=1)
    daily = np.nansum(values, axis=1) / np.maximum(counts, 1)
    return {str(year): float(daily[(years == year) & (counts > 0)].mean())
            for year in np.unique(years) if counts[years == year].sum() >= MIN_YEAR_EVENTS}


def trade_costs(panel: Panel, horizon: int, cost: float) -> np.ndarray | float:
    """사서 horizon거래일 뒤 팔 때의 비용. 체결 손실을 종목마다 알면 cost(수수료·세금)에 더한다."""
    if panel.slippage is None:
        return cost
    total = np.full(panel.open.shape, np.nan)
    total[:-horizon] = cost + panel.slippage[:-horizon] + panel.slippage[horizon:]
    return total


def study(panel: Panel, signals: dict[str, np.ndarray], eligible: np.ndarray, large: np.ndarray, horizons: list[int],
          split: int, cost: float, years: np.ndarray | None = None) -> list[dict[str, Any]]:
    """signals·eligible·large는 '살 수 있는 날' 행에 맞춘 것. split 앞에서 찾고 split부터 확인한다.

    cost는 종목마다 같은 왕복 비용이다. panel.slippage가 있으면 체결 손실을 뺀 수수료·세금만 준다.
    """
    # 하루 종일 한 가격이었던 날은 실제로 살 수 있었는지 알 수 없다
    buyable = eligible & ~np.isnan(panel.open) & (panel.high > panel.low)
    groups = {"all": buyable, "large": buyable & large, "small": buyable & ~large}
    results = []
    for horizon in horizons:
        excess = excess_returns(panel, buyable, horizon)
        costs = trade_costs(panel, horizon, cost)
        for key, signal in signals.items():
            for group, members in groups.items():
                picked = signal & members
                # 앞 기간의 매도일이 뒤 기간으로 넘어가지 않게 한다
                before = measure(excess, picked, 0, max(split - horizon, 0), horizon)
                after = measure(excess, picked, split, len(excess), horizon)
                paid = None if after is None else measure(excess - costs, picked, split, len(excess), horizon)
                results.append({"signal": key, "group": group, "horizon": horizon, "discovery": before, "holdout": after,
                                # 확인 기간에 비용까지 뺀 초과수익 (아래에서 사는 규칙에만 남긴다)
                                "net_return": None if paid is None else paid["mean"],
                                "by_year": yearly(excess, picked, years) if years is not None and before is not None else {}})
    for item in results:
        before = item["discovery"]
        item["direction"] = None if before is None else ("up" if before["t"] > 0 else "down")
        item["found"] = before is not None and 2 * student_tail(abs(before["t"]), before["blocks"] - 1) <= SIGNIFICANCE
    tested = sum(item["found"] for item in results)
    for item in results:
        after = item["holdout"]
        item["probability"], net = None, item["net_return"]
        item["net_return"] = None
        if not item["found"]:
            item["status"] = "insufficient" if item["discovery"] is None else "no_effect"
            continue
        if after is None:
            item["status"] = "inconclusive"
            continue
        sign = 1 if item["direction"] == "up" else -1
        item["probability"] = student_tail(sign * after["t"], after["blocks"] - 1)
        # 사는 규칙으로 쓸 때 비용까지 뺀 초과수익
        item["net_return"] = net if sign > 0 else None
        item["status"] = ("confirmed" if item["probability"] <= SIGNIFICANCE / tested
                          else "refuted" if sign * after["mean"] <= 0 else "inconclusive")
    return results
