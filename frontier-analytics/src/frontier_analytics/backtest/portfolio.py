"""다종목 포트폴리오 백테스트 (순수 함수, 롱 전용): 종목마다 같은 전략 신호(0~1)를 내고 종목당 비중 = 신호 / 종목 수로 현금을 나눈다.

시점 규칙은 단일 종목 엔진과 같다: t일 종가까지 정보로 신호 → t+1일 시가 체결. 리밸런싱 주기(N 거래일)마다 목표 비중을 맞춘다.
모든 종목의 거래일 합집합을 달력으로 쓰고, 해당 날짜에 일봉이 없는 종목은 그날 매매하지 않고 직전 종가로 평가한다.
신호 계산·체결 모두 일봉이 없으면 그 종목의 다음 일봉까지 미룬다(빠진 날 때문에 매도하거나 늦게 상장된 종목을 누락하지 않는다).
하루 거래량의 일정 비율까지만 체결하고, 못 채운 종목은 같은 목표 비중으로 다음 일봉에 이어서 체결한다.
벤치마크는 동일 비중 매수 후 보유(첫 거래일 리밸런싱 1회).
"""

from collections.abc import Mapping, Sequence
from datetime import datetime
from decimal import ROUND_DOWN, Decimal
from typing import Any

from frontier_analytics.backtest.dividends import Dividend, DividendLedger
from frontier_analytics.backtest.engine import CostModel, summary_metrics
from frontier_analytics.evaluation.performance import Fill, relative_metrics, trade_metrics
from frontier_analytics.strategy_engine.base import Bar, BuyAndHold, CapitalRaisePause, Strategy, signal_weight


def run_portfolio_backtest(
    bars_by_instrument: Mapping[str, Sequence[Bar]],
    strategy: Strategy,
    initial_cash: Decimal,
    costs: CostModel = CostModel(),
    rebalance_every: int = 1,
    dividends: Mapping[str, Sequence[Dividend]] | None = None,
    disclosures: Mapping[str, Sequence[datetime]] | None = None,
) -> dict[str, Any]:
    if not bars_by_instrument:
        raise ValueError("at least one instrument is required")
    if rebalance_every < 1:
        raise ValueError("rebalance_every must be >= 1")
    series = {k: sorted(v, key=lambda b: b.trade_date) for k, v in bars_by_instrument.items()}
    index = {k: {b.trade_date: i for i, b in enumerate(v)} for k, v in series.items()}
    calendar = sorted({b.trade_date for v in series.values() for b in v})
    ledger = DividendLedger(calendar, dividends)
    n = len(series)
    fee_rate, slip_rate, tax_rate = (CostModel.rate(costs.commission_bps), CostModel.rate(costs.slippage_bps),
                                     CostModel.rate(costs.sell_tax_bps))

    cash = initial_cash
    shares = {k: 0 for k in series}
    last_close: dict[str, Decimal] = {}
    # 체결 대기 목표 비중(종목별)과 신호 계산이 필요한 종목. 일봉이 없는 날은 다음 일봉까지 남겨 둔다.
    pending: dict[str, Decimal] = {}
    due: set[str] = set()
    equity: list[tuple[str, Decimal]] = []
    trades: list[dict[str, Any]] = []
    total_traded, limited = Decimal(0), 0

    for day_no, day in enumerate(calendar):
        cash += ledger.release(day, shares)
        today = {k: series[k][index[k][day]] for k in series if day in index[k]}
        # 1) 전날 신호로 오늘 시가 체결 (매도 먼저 해서 현금 확보)
        ready = [k for k in pending if k in today]
        if ready:
            equity_open = cash + sum(
                shares[k] * (today[k].open if k in today else last_close.get(k, Decimal(0))) for k in series
            )
            orders = []
            for k in ready:
                bar, weight = today[k], pending.pop(k)
                if bar.open <= 0:
                    continue
                target = int((equity_open * weight / bar.open).to_integral_value(ROUND_DOWN))
                if target != shares[k]:
                    orders.append((target - shares[k], k, bar, weight))
            sale_limited = False
            for delta, k, bar, weight in sorted(orders, key=lambda o: o[0]):
                if delta < 0:
                    wanted, price = -delta, bar.open * (1 - slip_rate)
                else:
                    price = bar.open * (1 + slip_rate)
                    wanted = min(delta, int((cash / (price * (1 + fee_rate))).to_integral_value(ROUND_DOWN)))
                qty = costs.fillable(wanted, bar.volume)
                if qty < wanted:
                    limited += 1
                    sale_limited |= delta < 0
                # 덜 팔려서 현금이 모자란 매수도 다음 일봉에 이어서 체결한다
                if qty < wanted or (sale_limited and qty < delta):
                    pending[k] = weight
                if qty <= 0:
                    continue
                if delta < 0:
                    gross = price * qty
                    fee, tax = gross * fee_rate, gross * tax_rate
                    cash += gross - fee - tax
                    shares[k] -= qty
                else:
                    gross = price * qty
                    fee, tax = gross * fee_rate, Decimal(0)
                    cash -= gross + fee
                    shares[k] += qty
                total_traded += gross
                trades.append({"date": day, "instrument_id": k, "side": "sell" if delta < 0 else "buy",
                               "quantity": qty, "price": format(price.normalize(), "f"),
                               "fee": format(fee.normalize(), "f"), "tax": format(tax.normalize(), "f")})
        # 2) 종가 평가
        for k, bar in today.items():
            last_close[k] = bar.close
        equity.append((day, cash + sum(shares[k] * last_close.get(k, Decimal(0)) for k in series)))
        # 3) 리밸런싱 날이면 다음 날 목표 비중 계산
        if day_no % rebalance_every == 0:
            due = set(series)
        # 공시 전략의 미체결 잔량은 정기 리밸런싱 사이에도 그날의 공시로 다시 확인한다.
        check_signals = due | pending.keys() if isinstance(strategy, CapitalRaisePause) else due
        for k in sorted(check_signals & today.keys()):
            history = series[k][: index[k][day] + 1]
            signal = signal_weight(strategy, history, disclosures.get(k, ()) if disclosures else ())
            if signal is None:
                pending.pop(k, None)
            else:
                pending[k] = signal / n
            due.discard(k)

    metrics = summary_metrics([v for _, v in equity], initial_cash, len(trades), total_traded)
    metrics["volume_limited_orders"] = limited
    if dividends:
        metrics["cash_dividends"] = format(ledger.total.normalize(), "f")
    final_positions = {k: v for k, v in shares.items() if v}
    return {"equity": equity, "trades": trades, "metrics": metrics, "final_positions": final_positions}


def portfolio_with_benchmark(
    bars_by_instrument: Mapping[str, Sequence[Bar]],
    strategy: Strategy,
    initial_cash: Decimal,
    costs: CostModel = CostModel(),
    rebalance_every: int = 1,
    dividends: Mapping[str, Sequence[Dividend]] | None = None,
    disclosures: Mapping[str, Sequence[datetime]] | None = None,
) -> dict[str, Any]:
    result = run_portfolio_backtest(bars_by_instrument, strategy, initial_cash, costs, rebalance_every, dividends, disclosures)
    # 벤치마크: 동일 비중 매수 후 보유 (리밸런싱 주기를 매우 길게 해서 첫날 한 번만 맞춘다)
    bench = run_portfolio_backtest(bars_by_instrument, BuyAndHold(), initial_cash, costs, rebalance_every=10**9, dividends=dividends)
    result["benchmark_metrics"] = bench["metrics"]
    fills = [Fill(t["instrument_id"], t["side"], t["quantity"], Decimal(t["price"]), Decimal(t["fee"]), Decimal(t["tax"]))
             for t in result["trades"]]
    result["metrics"] |= trade_metrics(fills) | relative_metrics(result["equity"], bench["equity"], initial_cash)
    return result
