"""시장 상태 판정 규칙 (순수 함수). 각 날짜의 판정은 그날 종가까지만 쓴다.

추세: 종가와 20일 평균이 모두 60일 평균 위면 bull, 모두 아래면 bear, 그 밖에는 sideways.
변동성: 20일 변동성이 직전 최대 250개 값의 상위 20%에 들면 high. 비교할 값이 120개보다 적으면 판정하지 않는다(None).
기간과 기준값은 널리 쓰는 값을 고른 초기 가정이며 과거 자료로 검증하지 않았다.
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal

from frontier_analytics.indicators.daily import pct_change, sma

SHORT, LONG = 20, 60
VOL_HISTORY, VOL_MIN_HISTORY = 250, 120
HIGH_VOL_PERCENTILE = 0.8
# 마지막 날을 판정하는 데 필요한 최대 일봉 수
LOOKBACK_BARS = VOL_HISTORY + SHORT + 2


@dataclass(frozen=True)
class Regime:
    # bull | bear | sideways
    trend: str
    # None이면 비교할 과거가 부족함
    high_volatility: bool | None
    close_vs_long: Decimal
    # 연율 환산 20일 변동성과, 직전 값들 중 이보다 작은 값의 비율
    volatility: float
    volatility_percentile: float | None

    @property
    def state(self) -> str:
        return "high_volatility" if self.high_volatility else self.trend


def _volatility(returns: Sequence[Decimal | None]) -> float | None:
    values = [float(r) for r in returns if r is not None]
    if len(values) < SHORT:
        return None
    mean = sum(values) / len(values)
    return math.sqrt(sum((v - mean) ** 2 for v in values) / (len(values) - 1) * 252)


def classify(closes: Sequence[Decimal]) -> list[Regime | None]:
    """입력과 같은 길이. 자료가 부족한 앞부분은 None."""
    short, long, returns = sma(closes, SHORT), sma(closes, LONG), pct_change(closes)
    volatilities = [_volatility(returns[max(0, i + 1 - SHORT) : i + 1]) for i in range(len(closes))]
    result: list[Regime | None] = []
    for i, close in enumerate(closes):
        average, volatility = long[i], volatilities[i]
        if not average or volatility is None:
            result.append(None)
            continue
        above = (close > average, short[i] > average)
        below = (close < average, short[i] < average)
        history = [v for v in volatilities[max(0, i - VOL_HISTORY) : i] if v is not None]
        rank = sum(v < volatility for v in history) / len(history) if len(history) >= VOL_MIN_HISTORY else None
        result.append(Regime("bull" if all(above) else "bear" if all(below) else "sideways",
                             None if rank is None else rank >= HIGH_VOL_PERCENTILE, close / average - 1, volatility, rank))
    return result


def returns_by_state(
    dates: Sequence[str], closes: Sequence[Decimal], equity: Sequence[tuple[str, Decimal]], benchmark: Sequence[tuple[str, Decimal]],
) -> dict[str, dict[str, float | int]]:
    """전날 종가로 판정한 상태별로 다음 날의 수익률을 모아 복리로 합친다. 판정할 수 없는 날은 unknown에 넣는다."""
    known = {day: "unknown" if regime is None else regime.state for day, regime in zip(dates, classify(closes))}
    totals: dict[str, list[float]] = {}
    for (day, before), (_, after), (_, base_before), (_, base_after) in zip(equity, equity[1:], benchmark, benchmark[1:]):
        bucket = totals.setdefault(known.get(day, "unknown"), [0, 1.0, 1.0])
        bucket[0] += 1
        bucket[1] *= float(after / before) if before > 0 else 1.0
        bucket[2] *= float(base_after / base_before) if base_before > 0 else 1.0
    return {state: {"days": int(days), "return": round(ours - 1, 6), "benchmark_return": round(base - 1, 6)}
            for state, (days, ours, base) in totals.items()}
