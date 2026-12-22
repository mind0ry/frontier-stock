"""전략 인터페이스와 내장 전략(버전 고정). 전략은 "그날 종가까지 알 수 있었던 정보"만 받아 목표 비중(0~1, 롱 전용)을 낸다.

전략 코드를 바꾸면 version을 올려 백테스트 결과와 구분한다. 레버리지·공매도는 초기 범위에서 금지(목표 비중 0~1).
"""

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Protocol

from frontier_analytics.indicators.daily import sma


# 새 전략이 쓸 수 있는 최대 과거 일수. 전략 계좌가 읽는 일봉 수(strategy_runner.LOOKBACK_BARS)와 같게 유지한다
MAX_HISTORY = 250


@dataclass(frozen=True)
class Bar:
    """전략이 보는 일봉 (가격은 Decimal)."""

    trade_date: str
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: int


class Strategy(Protocol):
    name: str
    version: str
    params: dict[str, Any]

    def target_weight(self, history: Sequence[Bar]) -> Decimal:
        """history[-1]이 오늘. 반환: 다음 거래일 시가에 맞출 목표 비중 (0~1)."""
        ...


class BuyAndHold:
    """벤치마크: 첫날부터 전액 보유."""

    name = "buy_and_hold"
    version = "1"

    def __init__(self) -> None:
        self.params: dict[str, Any] = {}

    def target_weight(self, history: Sequence[Bar]) -> Decimal:
        return Decimal(1)


class SmaCross:
    """단기 이동평균이 장기 이동평균 위면 전액 보유, 아니면 현금."""

    name = "sma_cross"
    version = "1"

    def __init__(self, short_window: int = 20, long_window: int = 60):
        if not 1 <= short_window < long_window:
            raise ValueError("require 1 <= short_window < long_window")
        self.short_window = short_window
        self.long_window = long_window
        self.params = {"short_window": short_window, "long_window": long_window}

    def target_weight(self, history: Sequence[Bar]) -> Decimal:
        if len(history) < self.long_window:
            return Decimal(0)
        closes = [b.close for b in history[-self.long_window :]]
        short = sma(closes, self.short_window)[-1]
        long = sma(closes, self.long_window)[-1]
        return Decimal(1) if short is not None and long is not None and short > long else Decimal(0)


class Momentum:
    """최근 skip일을 뺀 과거 lookback일 수익률이 양수면 보유 (절대 모멘텀)."""

    name = "momentum"
    version = "1"

    def __init__(self, lookback: int = 120, skip: int = 20):
        if not (1 <= lookback and 0 <= skip and lookback + skip < MAX_HISTORY):
            raise ValueError(f"require lookback >= 1, skip >= 0 and lookback + skip < {MAX_HISTORY}")
        self.lookback, self.skip = lookback, skip
        self.params = {"lookback": lookback, "skip": skip}

    def target_weight(self, history: Sequence[Bar]) -> Decimal:
        if len(history) <= self.lookback + self.skip:
            return Decimal(0)
        return Decimal(history[-1 - self.skip].close > history[-1 - self.skip - self.lookback].close)


class MeanReversion:
    """종가가 평균보다 표준편차의 entry_z배 넘게 떨어지면 사서, 평균을 회복하거나 max_hold일이 지나면 판다.

    보유 여부는 최근 max_hold일만 보고 정한다: 그 안에 매수 신호가 있고 그 뒤로 평균을 회복한 날이 없으면 보유.
    """

    name = "mean_reversion"
    version = "1"

    def __init__(self, window: int = 20, entry_z: float | str = 2, max_hold: int = 10):
        self.entry_z = Decimal(str(entry_z))
        if not (window >= 2 and max_hold >= 1 and window + max_hold < MAX_HISTORY and 0 < self.entry_z <= 10):
            raise ValueError(f"require window >= 2, max_hold >= 1, window + max_hold < {MAX_HISTORY}, 0 < entry_z <= 10")
        self.window, self.max_hold = window, max_hold
        self.params = {"window": window, "entry_z": str(self.entry_z), "max_hold": max_hold}

    def target_weight(self, history: Sequence[Bar]) -> Decimal:
        closes = [b.close for b in history[-(self.window + self.max_hold) :]]
        # 오늘부터 거꾸로 보며 매수 신호와 평균 회복 중 어느 쪽이 먼저 나오는지 찾는다
        for end in range(len(closes), max(self.window, len(closes) - self.max_hold + 1) - 1, -1):
            values = closes[end - self.window : end]
            mean = sum(values) / self.window
            if values[-1] >= mean:
                return Decimal(0)
            deviation = (sum((v - mean) ** 2 for v in values) / self.window).sqrt()
            if values[-1] < mean - self.entry_z * deviation:
                return Decimal(1)
        return Decimal(0)


STRATEGIES = {s.name: s for s in (BuyAndHold, SmaCross, Momentum, MeanReversion)}


def build_strategy(name: str, params: dict[str, Any]) -> Strategy:
    factory = STRATEGIES.get(name)
    if factory is None:
        raise ValueError(f"unknown strategy {name}")
    return factory(**params)
