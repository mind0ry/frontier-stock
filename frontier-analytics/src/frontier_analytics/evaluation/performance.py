"""성과 평가 지표 (순수 함수): 청산 거래 재구성, 승률·거래당 기대수익·손익비, 벤치마크 대비 초과수익·정보비율.

청산 거래 1건 = 매도 1회. 원가는 이동평균 단가(매수 수수료 포함), 손익은 매도 수수료·세금을 뺀 순손익이다.
청산이 없으면 승률 등은 0이 아니라 None(판단 불가)으로 둔다. 과거 시뮬레이션 지표이며 미래 수익을 보장하지 않는다.
"""

import math
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

TRADING_DAYS = 252


@dataclass(frozen=True)
class Fill:
    """체결 1건 (시간순으로 전달한다)."""

    instrument_id: str
    # buy | sell | split(보유 수량 조정: quantity는 증감, price는 단주 대금)
    side: str
    quantity: int
    price: Decimal
    fee: Decimal = Decimal(0)
    tax: Decimal = Decimal(0)


def closed_trades(fills: Iterable[Fill]) -> list[dict[str, Decimal]]:
    """매도마다 실현 순손익과 원가 대비 수익률을 계산한다."""
    book: dict[str, tuple[int, Decimal]] = {}  # 종목 → (수량, 총원가)
    closed = []
    for fill in fills:
        held, cost = book.get(fill.instrument_id, (0, Decimal(0)))
        if fill.side == "split":
            # 액면분할 등: 수량만 바뀌고 원가는 그대로다 (단주 대금 price만큼 원가를 줄인다)
            left = held + fill.quantity
            book[fill.instrument_id] = (left, max(cost - fill.price, Decimal(0)) if left else Decimal(0))
            continue
        gross = fill.price * fill.quantity
        if fill.side == "buy":
            book[fill.instrument_id] = (held + fill.quantity, cost + gross + fill.fee)
            continue
        if fill.quantity > held:
            raise ValueError(f"sell exceeds position for {fill.instrument_id}")
        basis = cost * fill.quantity / held
        pnl = gross - fill.fee - fill.tax - basis
        closed.append({"pnl": pnl, "return": pnl / basis if basis > 0 else Decimal(0)})
        book[fill.instrument_id] = (held - fill.quantity, cost - basis)
    return closed


def trade_metrics(fills: Iterable[Fill]) -> dict[str, Any]:
    closed = closed_trades(fills)
    n = len(closed)
    if n == 0:
        return {"closed_trades": 0, "win_rate": None, "expectancy": None, "expectancy_return": None,
                "profit_factor": None, "realized_pnl": "0"}
    wins = [c["pnl"] for c in closed if c["pnl"] > 0]
    loss = -sum((c["pnl"] for c in closed if c["pnl"] < 0), Decimal(0))
    total = sum((c["pnl"] for c in closed), Decimal(0))
    return {
        "closed_trades": n,
        "win_rate": round(len(wins) / n, 4),
        # 거래당 기대 손익(금액)과 기대 수익률(원가 대비 평균)
        "expectancy": format(round(total / n, 4), "f"),
        "expectancy_return": round(float(sum(c["return"] for c in closed) / n), 6),
        # 손실 거래가 없으면 정의되지 않는다
        "profit_factor": round(float(sum(wins, Decimal(0)) / loss), 4) if loss > 0 else None,
        "realized_pnl": format(round(total, 4), "f"),
    }


def max_drawdown(equity: Sequence[Decimal]) -> float:
    """고점 대비 최대 하락률 (0 이하)."""
    peak, worst = Decimal(0), Decimal(0)
    for value in equity:
        peak = max(peak, value)
        if peak > 0:
            worst = min(worst, value / peak - 1)
    return round(float(worst), 6)


def relative_metrics(
    equity: Sequence[tuple[str, Decimal]], benchmark: Sequence[tuple[str, Decimal]], initial_cash: Decimal
) -> dict[str, Any]:
    """같은 날짜·같은 초기 자본의 평가액 곡선끼리 비교한다."""
    if [d for d, _ in equity] != [d for d, _ in benchmark]:
        raise ValueError("equity and benchmark dates must match")
    if not equity:
        return {"excess_return": None, "tracking_error": None, "information_ratio": None}
    ours, base = [float(v) for _, v in equity], [float(v) for _, v in benchmark]
    active = [
        (a1 / a0) - (b1 / b0)
        for a0, a1, b0, b1 in zip(ours, ours[1:], base, base[1:]) if a0 > 0 and b0 > 0
    ]
    mean = sum(active) / len(active) if active else 0.0
    std = math.sqrt(sum((x - mean) ** 2 for x in active) / (len(active) - 1)) if len(active) > 1 else 0.0
    return {
        "excess_return": round((ours[-1] - base[-1]) / float(initial_cash), 6),
        "tracking_error": round(std * math.sqrt(TRADING_DAYS), 6),
        "information_ratio": round(mean / std * math.sqrt(TRADING_DAYS), 4) if std > 0 else None,
    }
