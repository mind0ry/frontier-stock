"""샤프 지수의 통계적 유의성 (순수 함수): 확률적 샤프(PSR)와, 여러 번 시도한 효과를 뺀 디플레이티드 샤프(DSR).

Bailey & López de Prado의 식을 따른다. 모두 연환산하지 않은 일간 샤프로 계산한다. 값은 "진짜 샤프가 기준보다 클 확률"의
근사치이며, 일간 수익률이 서로 독립이라는 가정이 깨지면 과대평가될 수 있다.
"""

import math
from collections.abc import Sequence
from statistics import NormalDist, variance

_NORMAL = NormalDist()
_EULER = 0.5772156649015329


def returns(values: Sequence[float]) -> list[float]:
    return [b / a - 1 for a, b in zip(values, values[1:]) if a > 0]


def daily_sharpe(sample: Sequence[float]) -> float:
    if len(sample) < 2 or (var := variance(sample)) <= 1e-18:
        return 0.0
    return sum(sample) / len(sample) / math.sqrt(var)


def expected_max_sharpe(trial_sharpes: Sequence[float]) -> float:
    """실력이 전혀 없어도 이만큼 시도하면 우연히 나올 수 있는 최고 샤프의 기댓값."""
    n = len(trial_sharpes)
    if n < 2:
        return 0.0
    spread = math.sqrt(variance(trial_sharpes))
    return spread * ((1 - _EULER) * _NORMAL.inv_cdf(1 - 1 / n) + _EULER * _NORMAL.inv_cdf(1 - 1 / (n * math.e)))


def probabilistic_sharpe(sample: Sequence[float], benchmark: float = 0.0) -> float | None:
    """관측한 수익률의 진짜 샤프가 benchmark보다 클 확률. 표본이 적거나 변동이 없으면 None."""
    n = len(sample)
    if n < 20 or (sharpe := daily_sharpe(sample)) == 0.0:
        return None
    mean = sum(sample) / n
    m2, m3, m4 = (sum((x - mean) ** k for x in sample) / n for k in (2, 3, 4))
    skew, kurtosis = m3 / m2**1.5, m4 / m2**2
    denominator = 1 - skew * sharpe + (kurtosis - 1) / 4 * sharpe**2
    if denominator <= 0:
        return None
    return round(_NORMAL.cdf((sharpe - benchmark) * math.sqrt(n - 1) / math.sqrt(denominator)), 4)
