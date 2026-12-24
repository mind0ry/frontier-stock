"""일봉 백테스트 엔진 (순수 함수, 단일 종목·롱 전용).

시점 규칙: t일 종가까지의 데이터로 신호를 만들고 t+1일 시가에 체결한다(미래 정보 차단).
체결량: 하루 거래량의 일정 비율까지만 체결한다. 못 채운 수량은 다음 날 목표 비중에 맞춰 이어서 체결한다.
비용: 매매 수수료·슬리피지(양방향), 매도 거래세(국내 등). 수량은 정수 주(소수점 매매 없음). 금액은 Decimal.
성과 지표는 float로 계산한다(표시용). 이 결과는 과거 시뮬레이션이며 미래 수익을 보장하지 않는다.
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime
from decimal import ROUND_DOWN, Decimal
from typing import Any

from frontier_analytics.backtest.dividends import Dividend, DividendLedger
from frontier_analytics.strategy_engine.base import Bar, Strategy, signal_weight

TRADING_DAYS = 252


@dataclass(frozen=True)
class CostModel:
    commission_bps: Decimal = Decimal("1.5")
    slippage_bps: Decimal = Decimal("5")
    sell_tax_bps: Decimal = Decimal("18")
    # 하루 거래량 중 체결할 수 있는 최대 비율 (검증하지 않은 초기 가정). None이면 제한하지 않는다
    max_volume_ratio: Decimal | None = Decimal("0.1")

    def fillable(self, quantity: int, volume: int) -> int:
        return quantity if self.max_volume_ratio is None else min(quantity, int(volume * self.max_volume_ratio))

    def as_json(self) -> dict[str, str | None]:
        return {k: None if v is None else str(v) for k, v in vars(self).items()}

    @staticmethod
    def rate(bps: Decimal) -> Decimal:
        return bps / Decimal(10000)


@dataclass(frozen=True)
class Trade:
    trade_date: str
    side: str
    quantity: int
    price: Decimal
    fee: Decimal
    tax: Decimal


@dataclass
class BacktestResult:
    equity: list[tuple[str, Decimal]] = field(default_factory=list)
    trades: list[Trade] = field(default_factory=list)
    metrics: dict[str, Any] = field(default_factory=dict)


def summary_metrics(equity: Sequence[Decimal], initial: Decimal, trades: int, total_traded: Decimal) -> dict:
    values = [float(v) for v in equity]
    if not values:
        return {"days": 0, "trades": trades}
    total_return = values[-1] / float(initial) - 1
    years = len(values) / TRADING_DAYS
    cagr = (values[-1] / float(initial)) ** (1 / years) - 1 if years > 0 and values[-1] > 0 else -1.0
    daily = [b / a - 1 for a, b in zip(values, values[1:]) if a > 0]
    mean = sum(daily) / len(daily) if daily else 0.0
    std = math.sqrt(sum((r - mean) ** 2 for r in daily) / (len(daily) - 1)) if len(daily) > 1 else 0.0
    downside = [r for r in daily if r < 0]
    down_std = math.sqrt(sum(r * r for r in downside) / len(downside)) if downside else 0.0
    peak, max_dd = values[0], 0.0
    for v in values:
        peak = max(peak, v)
        max_dd = min(max_dd, v / peak - 1)
    avg_equity = sum(values) / len(values)
    return {
        "days": len(values),
        "trades": trades,
        "total_return": round(total_return, 6),
        "cagr": round(cagr, 6),
        "volatility": round(std * math.sqrt(TRADING_DAYS), 6),
        "sharpe": round(mean / std * math.sqrt(TRADING_DAYS), 4) if std > 0 else 0.0,
        "sortino": round(mean / down_std * math.sqrt(TRADING_DAYS), 4) if down_std > 0 else 0.0,
        "max_drawdown": round(max_dd, 6),
        # 연환산 회전율 = 총 매매대금 / 평균 평가액 / 연수
        "turnover": round(float(total_traded) / avg_equity / years, 4) if years > 0 and avg_equity > 0 else 0.0,
        "final_equity": str(equity[-1]),
    }


def run_backtest(
    bars: Sequence[Bar],
    strategy: Strategy,
    initial_cash: Decimal,
    costs: CostModel = CostModel(),
    start_index: int = 0,
    dividends: Sequence[Dividend] = (),
    disclosures: Sequence[datetime] = (),
) -> BacktestResult:
    """start_index 이전 일봉은 지표 계산(워밍업)에만 쓰고 매매·평가는 start_index부터 한다."""
    bars = sorted(bars, key=lambda b: b.trade_date)
    ledger = DividendLedger([b.trade_date for b in bars], {"": dividends})
    result = BacktestResult()
    cash, shares = initial_cash, 0
    pending_weight: Decimal | None = None
    total_traded, limited = Decimal(0), 0
    fee_rate, slip_rate, tax_rate = (
        costs.rate(costs.commission_bps),
        costs.rate(costs.slippage_bps),
        costs.rate(costs.sell_tax_bps),
    )

    for i, bar in enumerate(bars):
        if i < start_index:
            # 워밍업 구간: 매매 없음. 시작 전날 종가 기준 신호만 만든다.
            if i == start_index - 1:
                pending_weight = signal_weight(strategy, bars[: i + 1], disclosures)
            continue
        cash += ledger.release(bar.trade_date, {"": shares})
        # 1) 전날 신호를 오늘 시가에 체결
        if pending_weight is not None and bar.open > 0:
            equity_at_open = cash + shares * bar.open
            target_shares = int((equity_at_open * pending_weight / bar.open).to_integral_value(ROUND_DOWN))
            delta = target_shares - shares
            if delta > 0:
                price = bar.open * (1 + slip_rate)
                # 수수료 포함 현금 한도 안에서만 매수
                affordable = int((cash / (price * (1 + fee_rate))).to_integral_value(ROUND_DOWN))
                wanted = min(delta, affordable)
                qty = costs.fillable(wanted, bar.volume)
                limited += qty < wanted
                if qty > 0:
                    gross = price * qty
                    fee = gross * fee_rate
                    cash -= gross + fee
                    shares += qty
                    total_traded += gross
                    result.trades.append(Trade(bar.trade_date, "buy", qty, price, fee, Decimal(0)))
            elif delta < 0:
                qty = costs.fillable(-delta, bar.volume)
                limited += qty < -delta
                if qty > 0:
                    price = bar.open * (1 - slip_rate)
                    gross = price * qty
                    fee, tax = gross * fee_rate, gross * tax_rate
                    cash += gross - fee - tax
                    shares -= qty
                    total_traded += gross
                    result.trades.append(Trade(bar.trade_date, "sell", qty, price, fee, tax))
        # 2) 오늘 종가 기준 평가
        result.equity.append((bar.trade_date, cash + shares * bar.close))
        # 3) 오늘 종가까지 정보로 다음 날 목표 비중 결정
        pending_weight = signal_weight(strategy, bars[: i + 1], disclosures)

    result.metrics = summary_metrics([v for _, v in result.equity], initial_cash, len(result.trades), total_traded)
    # 거래량 한도 때문에 원하는 만큼 체결하지 못한 횟수
    result.metrics["volume_limited_orders"] = limited
    if dividends:
        result.metrics["cash_dividends"] = format(ledger.total.normalize(), "f")
    return result
