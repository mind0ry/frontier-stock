"""국내 주식의 호가 단위와 체결 손실 가정: 기본 슬리피지와 호가 한 칸 가운데 큰 쪽만큼 불리하게 체결된다고 본다.

가격이 싼 주식은 호가 한 칸이 가격의 0.1~0.25%라서 고정 0.05%로는 비용을 실제보다 작게 센다.
호가 단위는 2023-01-25부터의 유가증권·코스닥 공통 표다(docs/DECISIONS.md). 그 전에는 단위가 더 컸으므로 과거 비용은 여전히 작게 세는 편이다.
ETF·ETN과 미국 주식은 기본 슬리피지만 쓴다. 기본 슬리피지가 0이면 비용 없는 계산을 원한 것이므로 그대로 0이다.
"""

from decimal import Decimal

import numpy as np

# (이 가격 미만, 단위)
TICKS = ((2_000, 1), (5_000, 5), (20_000, 10), (50_000, 50), (200_000, 100), (500_000, 500))
MAX_TICK = 1_000


def slippage(price: Decimal, base: Decimal, korean_stock: bool) -> Decimal:
    """한쪽 거래의 체결 손실 비율. base는 기본 슬리피지 비율."""
    if not korean_stock or price <= 0 or base == 0:
        return base
    tick = next((unit for below, unit in TICKS if price < below), MAX_TICK)
    return max(base, tick / price)


def slippage_rates(prices: np.ndarray, base: float) -> np.ndarray:
    """slippage와 같은 계산을 국내 주식 가격 행렬에 한다. 가격이 없는 곳은 base."""
    if base == 0:
        return np.zeros(prices.shape)
    ticks = np.select([prices < below for below, _ in TICKS], [unit for _, unit in TICKS], MAX_TICK)
    with np.errstate(invalid="ignore", divide="ignore"):
        rates = ticks / prices
    return np.where(prices > 0, np.maximum(rates, base), base)
