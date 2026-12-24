"""일봉 지표 계산 (순수 함수, Decimal): 수익률, 단순이동평균, 이전 N일 평균 거래량.
결과 목록은 입력과 같은 길이이며 계산 불가 구간은 None."""

from collections.abc import Sequence
from decimal import Decimal


def pct_change(values: Sequence[Decimal]) -> list[Decimal | None]:
    """전일 대비 변화율. 첫 값과 전일 값이 0 이하인 경우 None."""
    result: list[Decimal | None] = [None]
    for prev, cur in zip(values, values[1:]):
        result.append((cur / prev - 1) if prev > 0 else None)
    return result[: len(values)]


def sma(values: Sequence[Decimal], window: int) -> list[Decimal | None]:
    """단순이동평균 (오늘 포함 window개)."""
    if window < 1:
        raise ValueError("window must be >= 1")
    result: list[Decimal | None] = []
    running = Decimal(0)
    for i, value in enumerate(values):
        running += value
        if i >= window:
            running -= values[i - window]
        result.append(running / window if i + 1 >= window else None)
    return result


def prior_mean(values: Sequence[Decimal | int], window: int) -> list[Decimal | None]:
    """오늘을 제외한 이전 window개 평균 (거래량 급증 비교용)."""
    if window < 1:
        raise ValueError("window must be >= 1")
    result: list[Decimal | None] = []
    for i in range(len(values)):
        if i < window:
            result.append(None)
        else:
            result.append(Decimal(sum(values[i - window : i])) / window)
    return result
