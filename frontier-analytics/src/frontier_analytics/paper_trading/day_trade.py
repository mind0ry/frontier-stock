"""단타(당일 매매) 규칙과 하루치 계산. DB를 쓰지 않는 순수 계산이라 모의 계좌와 과거 검증이 같은 함수를 쓴다.

방식: 장 시작 뒤 첫 구간(기본 30분)의 고가를 거래량과 함께 넘는 종목을 다음 1분봉 시가에 사고,
손절가·목표가·마감 전 정리 가운데 먼저 닿는 것으로 판다. 하루를 넘겨 들고 가지 않는다.

위험 한도(규칙으로 바꿀 수 있지만 상한을 넘기지 못한다):
- 한 번의 거래에서 잃을 수 있는 돈: 자본의 0.3% (상한 1%). 비용까지 넣어 수량을 정한다.
- 한 종목에 넣는 돈: 자본의 10% (상한 20%)이면서 계좌 전체의 3%를 넘지 않는다(day_runner가 position_cap으로 넘긴다).
  가격이 한 번에 뚝 떨어지면 손절가에 팔 수 없으므로, 손절이 아니라 넣은 금액이 마지막 안전선이다. 동시에 3종목(상한 5)까지.
- 하루 손실이 자본의 1%(상한 3%)에 닿으면 모두 팔고 그날은 쉰다. 연속 2번 잃어도 그날은 새로 사지 않는다.
- 그날 보고 있는 종목들이 시가보다 평균 0.5% 넘게 빠져 있으면 새로 사지 않는다. 큰 흐름이 하락 추세면 금액을 절반으로 줄인다.
- 한 달 손실이 5%(상한 10%)에 닿으면 그 달은 쉰다 (day_runner가 판단해 blocked로 넘긴다).

가정: 신호가 난 1분봉 바로 다음 봉의 시가에 살 수 있다고 본다. 시세를 몇 분마다 받아 오는 방식에서는 실제로 더 늦게 사게 된다.
손절은 손절가(갭으로 뛰어넘으면 시가)에서 호가 한 칸 불리하게, 목표가는 지정가로 그 값에 체결된다고 본다.
한 봉에서 손절가와 목표가에 모두 닿으면 손절로 센다.
"""

from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass, field
from decimal import ROUND_DOWN, Decimal
from typing import Any

from frontier_analytics.backtest.engine import CostModel
from frontier_analytics.backtest.ticks import slippage

NAME = "day_trade"
VERSION = "1"
CLIENT_REF = f"strategy:{NAME}"
# 손절 폭이 이보다 좁으면 잡음에 걸리므로 이만큼으로 넓힌다
MIN_STOP = Decimal("0.005")
# 사려는 수량은 직전 몇 분 거래량의 이 비율을 넘기지 않는다
LIQUIDITY_BARS = 5
LIQUIDITY_RATIO = Decimal("0.05")
# 첫 구간의 분봉이 이 비율보다 적게 들어온 종목은 그날 보지 않는다
MIN_RANGE_COVERAGE = Decimal("0.6")
PERCENT = Decimal(100)
# 정수여야 하는 규칙
WHOLE = ("watch", "range_minutes", "max_positions", "max_trades", "loss_streak")

REASONS = {
    "stop": "손절", "target": "목표가", "close": "마감 전 정리", "daily_loss": "하루 손실 한도", "end_of_data": "시세 끊김",
}
HALTS = {
    "daily_loss": "하루 손실 한도에 닿아 모두 팔고 쉽니다", "loss_streak": "연속으로 잃어 오늘은 새로 사지 않습니다",
    "monthly_loss": "이번 달 손실 한도에 닿아 이번 달은 쉽니다", "max_trades": "오늘 거래 횟수를 다 썼습니다",
}


def _clock(value: str) -> int:
    hour, _, minute = value.partition(":")
    if not (hour.isdigit() and minute.isdigit() and int(hour) < 24 and int(minute) < 60):
        raise ValueError(f"time must look like 13:00, got {value}")
    return int(hour) * 60 + int(minute)


@dataclass(frozen=True)
class DayTrade:
    """단타 규칙. 비율은 모두 % 단위다."""

    watch: int = 30
    range_minutes: int = 30
    entry_until: str = "13:00"
    exit_at: str = "15:15"
    risk_per_trade: Decimal = Decimal("0.3")
    max_position: Decimal = Decimal("10")
    max_positions: int = 3
    max_trades: int = 6
    daily_loss: Decimal = Decimal("1")
    monthly_loss: Decimal = Decimal("5")
    stop_max: Decimal = Decimal("2")
    reward: Decimal = Decimal("2")
    volume_ratio: Decimal = Decimal("1.5")
    max_gain: Decimal = Decimal("15")
    loss_streak: int = 2
    minute_source: str = "kis"
    # 볼 종목들의 시가 대비 평균이 이보다 낮으면 새로 사지 않는다 (%)
    market_floor: Decimal = Decimal("-0.5")

    def __post_init__(self) -> None:
        for name in ("risk_per_trade", "max_position", "daily_loss", "monthly_loss", "stop_max", "reward", "volume_ratio", "max_gain",
                     "market_floor"):
            object.__setattr__(self, name, Decimal(str(getattr(self, name))))
        # (이름, 최소, 최대): 최대는 설정을 잘못 넣어도 위험해지지 않게 막는 상한이다
        limits = (
            ("watch", 5, 50), ("range_minutes", 5, 60), ("max_positions", 1, 5), ("max_trades", 1, 10), ("loss_streak", 1, 10),
            ("risk_per_trade", Decimal("0.05"), 1), ("max_position", 1, 20), ("daily_loss", Decimal("0.2"), 3),
            ("monthly_loss", 1, 10), ("stop_max", Decimal("0.5"), 5), ("reward", 1, 5), ("volume_ratio", 0, 10), ("max_gain", 1, 29),
            ("market_floor", -5, 1),
        )
        for name, low, high in limits:
            value = getattr(self, name)
            if name in WHOLE and type(value) is not int:
                raise ValueError(f"{name} must be an integer")
            if not low <= value <= high:
                raise ValueError(f"{name} must be between {low} and {high}")
        if self.daily_loss < self.risk_per_trade:
            raise ValueError("daily_loss must not be smaller than risk_per_trade")
        if not _clock(self.entry_until) < _clock(self.exit_at) <= _clock("15:20"):
            raise ValueError("require entry_until < exit_at <= 15:20")
        if not self.minute_source or len(self.minute_source) > 50:
            raise ValueError("minute_source is required")

    @property
    def params(self) -> dict[str, Any]:
        return {key: str(value) if isinstance(value, Decimal) else value for key, value in asdict(self).items()}


@dataclass(frozen=True)
class Minute:
    """1분봉. minute은 한국 시간 자정부터의 분(09:00 = 540)이며 그 1분의 시작이다."""

    minute: int
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: int


@dataclass(frozen=True)
class Fill:
    instrument_id: str
    side: str
    quantity: int
    price: Decimal
    fee: Decimal
    tax: Decimal
    minute: int
    # buy: entry | sell: REASONS의 키
    reason: str
    stop: Decimal | None = None
    target: Decimal | None = None


@dataclass
class _Position:
    quantity: int
    entry: Decimal
    cost: Decimal
    stop: Decimal
    target: Decimal
    risk: Decimal
    last: Decimal


@dataclass
class DayResult:
    fills: list[Fill] = field(default_factory=list)
    # 끝난 거래의 비용 뺀 손익 (순서대로)
    trades: list[Decimal] = field(default_factory=list)
    halted: str | None = None
    open_positions: int = 0
    watched: int = 0
    signals: int = 0
    last_minute: int | None = None
    # 그날 장이 약해서 사지 않은 신호 수와, 마지막 분의 시가 대비 평균
    weak_market: int = 0
    market_change: Decimal | None = None

    @property
    def pnl(self) -> Decimal:
        return sum(self.trades, Decimal(0))


def label(minute: int) -> str:
    return f"{minute // 60:02d}:{minute % 60:02d}"


def simulate_day(
    bars: Mapping[str, Sequence[Minute]], equity: Decimal, rules: DayTrade, costs: CostModel, *, final: bool, blocked: str | None = None,
    korean: bool = True, position_cap: Decimal | None = None,
) -> DayResult:
    """하루치 분봉으로 그날의 체결을 계산한다. 같은 분봉이면 언제 불러도 앞부분의 결과가 같다(뒤에 분봉이 더 붙어도 앞은 안 바뀐다).

    equity: 그날 시작할 때 쓸 수 있는 현금. final: 그날 시세가 더 오지 않는다(남은 보유는 마지막 값에 정리한다).
    blocked: 새로 사지 않는 이유(한 달 손실 한도 등). position_cap: 한 종목에 넣을 수 있는 최대 금액.
    """
    result = DayResult(watched=len(bars), halted=blocked)
    series = {i: {m.minute: m for m in rows} for i, rows in sorted(bars.items()) if rows}
    minutes = sorted({m for rows in series.values() for m in rows})
    if not minutes or equity <= 0:
        return result
    result.last_minute = minutes[-1]
    opened = minutes[0]
    range_end, entry_until, exit_at = opened + rules.range_minutes, _clock(rules.entry_until), _clock(rules.exit_at)
    fee_rate, tax_rate = CostModel.rate(costs.commission_bps), CostModel.rate(costs.sell_tax_bps)
    base_slip = CostModel.rate(costs.slippage_bps)
    risk_budget = equity * rules.risk_per_trade / PERCENT
    position_budget = equity * rules.max_position / PERCENT
    if position_cap is not None:
        position_budget = min(position_budget, position_cap)
    loss_limit = -equity * rules.daily_loss / PERCENT

    # 첫 구간의 고가·저가·분당 평균 거래량
    ranges: dict[str, tuple[Decimal, Decimal, Decimal]] = {}
    for instrument_id, rows in series.items():
        first = [rows[m] for m in range(opened, range_end) if m in rows]
        if len(first) >= rules.range_minutes * MIN_RANGE_COVERAGE:
            ranges[instrument_id] = (max(b.high for b in first), min(b.low for b in first),
                                     Decimal(sum(b.volume for b in first)) / len(first))

    cash = equity
    held: dict[str, _Position] = {}
    waiting: list[str] = []
    traded: set[str] = set()
    paid: dict[str, Decimal] = {}
    volume: dict[str, Decimal] = {}
    recent: dict[str, list[int]] = {}
    day_open: dict[str, Decimal] = {}
    last_close: dict[str, Decimal] = {}
    streak, force_exit = 0, False

    def slip(price: Decimal) -> Decimal:
        return slippage(price, base_slip, korean)

    def sell(instrument_id: str, base: Decimal, minute: int, reason: str, exact: bool = False) -> None:
        nonlocal cash, streak
        position = held.pop(instrument_id)
        price = base if exact else base * (1 - slip(base))
        gross = price * position.quantity
        fee, tax = gross * fee_rate, gross * tax_rate
        cash += gross - fee - tax
        result.fills.append(Fill(instrument_id, "sell", position.quantity, price, fee, tax, minute, reason))
        profit = gross - fee - tax - position.cost
        result.trades.append(profit)
        streak = streak + 1 if profit < 0 else 0

    for minute in minutes:
        entering, waiting = waiting, []
        # 신호를 고르기 전에 이 분의 장 분위기를 먼저 구한다 (모두 이 봉이 끝났을 때 알 수 있는 값)
        for instrument_id, rows in series.items():
            if (bar := rows.get(minute)) is not None:
                day_open.setdefault(instrument_id, bar.open)
                last_close[instrument_id] = bar.close
        result.market_change = sum((last_close[i] / day_open[i] - 1 for i in last_close), Decimal(0)) / len(last_close) * PERCENT
        for instrument_id, rows in series.items():
            bar = rows.get(minute)
            if bar is None:
                continue
            if instrument_id in entering and not result.halted and len(held) < rules.max_positions:
                price = bar.open * (1 + slip(bar.open))
                high, low, _ = ranges[instrument_id]
                distance = max(price - max(low, price * (1 - rules.stop_max / PERCENT)), price * MIN_STOP)
                # 팔 때의 수수료·세금·체결 손실까지 잃는 돈에 넣는다
                exit_cost = price * (fee_rate * 2 + tax_rate + slip(price))
                quantity = min(
                    int((risk_budget / (distance + exit_cost)).to_integral_value(ROUND_DOWN)),
                    int((min(position_budget, cash) / (price * (1 + fee_rate))).to_integral_value(ROUND_DOWN)),
                    int(sum(recent.get(instrument_id, [])) * LIQUIDITY_RATIO),
                )
                if quantity >= 1:
                    gross = price * quantity
                    fee = gross * fee_rate
                    cash -= gross + fee
                    stop, target = price - distance, price + distance * rules.reward
                    held[instrument_id] = _Position(quantity, price, gross + fee, stop, target, distance, bar.close)
                    traded.add(instrument_id)
                    result.fills.append(Fill(instrument_id, "buy", quantity, price, fee, Decimal(0), minute, "entry", stop, target))

            position = held.get(instrument_id)
            if position is not None:
                position.last = bar.close
                if force_exit:
                    sell(instrument_id, bar.open, minute, "daily_loss")
                elif minute >= exit_at:
                    sell(instrument_id, bar.open, minute, "close")
                elif bar.low <= position.stop:
                    sell(instrument_id, min(position.stop, bar.open), minute, "stop")
                elif bar.high >= position.target:
                    sell(instrument_id, position.target, minute, "target", exact=True)
                elif bar.high >= position.entry + position.risk:
                    # 손절 폭만큼 오르면 손절가를 본전(비용 포함)으로 올린다
                    position.stop = max(position.stop, position.entry * (1 + fee_rate * 2 + tax_rate))

            # 신호: 이 봉이 끝났을 때 알 수 있는 것만 쓴다. 체결은 다음 봉 시가
            paid[instrument_id] = paid.get(instrument_id, Decimal(0)) + bar.close * bar.volume
            volume[instrument_id] = volume.get(instrument_id, Decimal(0)) + bar.volume
            recent[instrument_id] = [*recent.get(instrument_id, [])[-(LIQUIDITY_BARS - 1):], bar.volume]
            if (result.halted or instrument_id not in ranges or instrument_id in traded or instrument_id in held
                    or not range_end <= minute < entry_until):
                continue
            high, _, average = ranges[instrument_id]
            vwap = paid[instrument_id] / volume[instrument_id] if volume[instrument_id] else bar.close
            if (bar.close > high and bar.volume >= average * rules.volume_ratio and bar.close >= vwap
                    and bar.close <= day_open[instrument_id] * (1 + rules.max_gain / PERCENT)
                    and len(held) + len(waiting) < rules.max_positions
                    and len(traded) + len(waiting) < rules.max_trades):
                if result.market_change < rules.market_floor:
                    result.weak_market += 1
                    continue
                waiting.append(instrument_id)
                result.signals += 1

        if force_exit and not held:
            force_exit = False
        if not result.halted:
            # 지금 팔면 남는 돈으로 하루 손익을 본다 (보유분은 마지막 값에서 비용을 뺀다)
            open_value = sum((p.last * p.quantity * (1 - fee_rate - tax_rate - slip(p.last)) - p.cost for p in held.values()), Decimal(0))
            if result.pnl + open_value <= loss_limit:
                result.halted, waiting, force_exit = "daily_loss", [], bool(held)
            elif streak >= rules.loss_streak:
                result.halted, waiting = "loss_streak", []
            elif len(traded) >= rules.max_trades and not held:
                result.halted = "max_trades"

    if final:
        for instrument_id in list(held):
            sell(instrument_id, held[instrument_id].last, minutes[-1], "end_of_data")
    result.open_positions = len(held)
    return result
