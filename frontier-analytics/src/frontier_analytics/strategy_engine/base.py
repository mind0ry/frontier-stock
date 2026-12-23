"""전략 인터페이스와 내장 전략(버전 고정). 전략은 "그날 종가까지 알 수 있었던 정보"만 받아 목표 비중(0~1, 롱 전용)을 낸다.

전략 코드를 바꾸면 version을 올려 백테스트 결과와 구분한다. 레버리지·공매도는 초기 범위에서 금지(목표 비중 0~1).
"""

from bisect import bisect_right
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Any, Protocol
from zoneinfo import ZoneInfo

from frontier_analytics.indicators.daily import sma


# 새 전략이 쓸 수 있는 최대 과거 일수. 전략 계좌가 읽는 일봉 수(strategy_runner.LOOKBACK_BARS)와 같게 유지한다
MAX_HISTORY = 250
DISCLOSURE_TZ = ZoneInfo("Asia/Seoul")


@dataclass(frozen=True)
class Bar:
    """전략이 보는 일봉 (가격은 Decimal)."""

    trade_date: str
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: int
    available_at: datetime | None = None


class Strategy(Protocol):
    name: str
    version: str
    params: dict[str, Any]

    def target_weight(self, history: Sequence[Bar]) -> Decimal | None:
        """다음 거래일 시가에 맞출 목표 비중(0~1). None은 주문 없음."""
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


class CapitalRaisePause:
    """유상증자 원결정이 알려진 날부터 N일 동안 재조정을 건너뛴다. 보유분은 유지한다."""

    name = "capital_raise_pause"
    version = "1"

    def __init__(self, pause_days: int = 5):
        if type(pause_days) is not int or not 1 <= pause_days <= 90:
            raise ValueError("pause_days must be an integer between 1 and 90")
        self.pause_days = pause_days
        self.params = {"pause_days": pause_days}

    def target_weight(self, history: Sequence[Bar], latest_disclosure: datetime | None = None) -> Decimal | None:
        earliest_day = date.fromisoformat(history[-1].trade_date) - timedelta(days=self.pause_days - 1)
        earliest = datetime.combine(earliest_day, time.min, DISCLOSURE_TZ)
        return None if latest_disclosure is not None and latest_disclosure >= earliest else Decimal(1)


def signal_weight(
    strategy: Strategy, history: Sequence[Bar], disclosures: Sequence[datetime] = (),
) -> Decimal | None:
    """신호 시각까지 공개된 가장 최근 원결정만 공시 전략에 전달한다. None이면 새 목표를 잡지 않는다."""
    if isinstance(strategy, CapitalRaisePause):
        as_of = history[-1].available_at
        if as_of is None:
            raise ValueError("capital_raise_pause requires the bar's available_at")
        end = bisect_right(disclosures, as_of)
        weight = strategy.target_weight(history, disclosures[end - 1] if end else None)
    else:
        weight = strategy.target_weight(history)
    return None if weight is None else min(max(weight, Decimal(0)), Decimal(1))


STRATEGIES = {s.name: s for s in (BuyAndHold, SmaCross, Momentum, MeanReversion, CapitalRaisePause)}


def build_strategy(name: str, params: dict[str, Any]) -> Strategy:
    factory = STRATEGIES.get(name)
    if factory is None:
        raise ValueError(f"unknown strategy {name}")
    return factory(**params)
