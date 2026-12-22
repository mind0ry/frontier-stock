"""전략 인터페이스와 내장 전략(버전 고정). 전략은 "그날 종가까지 알 수 있었던 정보"만 받아 목표 비중(0~1, 롱 전용)을 낸다.

전략 코드를 바꾸면 version을 올려 백테스트 결과와 구분한다. 레버리지·공매도는 초기 범위에서 금지(목표 비중 0~1).
"""

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Protocol

from frontier_analytics.indicators.daily import sma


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


STRATEGIES = {"buy_and_hold": BuyAndHold, "sma_cross": SmaCross}


def build_strategy(name: str, params: dict[str, Any]) -> Strategy:
    factory = STRATEGIES.get(name)
    if factory is None:
        raise ValueError(f"unknown strategy {name}")
    return factory(**params)
