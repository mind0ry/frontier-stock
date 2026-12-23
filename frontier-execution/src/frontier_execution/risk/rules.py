"""주문 의도의 결정론적 위험 검증 (순수 함수). 확인할 수 없는 항목은 통과가 아니라 거절로 처리한다.

매도는 위험을 줄이므로 금액·횟수·손실 한도와 계좌 차단에서 제외한다. 긴급 정지·시세·거래시간·보유 수량은 매도에도 적용한다.
"""

from dataclasses import dataclass
from datetime import date, datetime, time
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

# 거래소(MIC) → (통화, 거래일 달력)
EXCHANGES = {"XKRX": ("KRW", "XKRX"), "XKOS": ("KRW", "XKRX"), "XNYS": ("USD", "XNYS"), "XNAS": ("USD", "XNYS"),
             "XASE": ("USD", "XNYS"), "ARCX": ("USD", "XNYS")}
# 정규장 시간. 조기 폐장일은 반영하지 않는다
MARKET_HOURS = {"XKRX": (ZoneInfo("Asia/Seoul"), time(9, 0), time(15, 30)),
                "XNYS": (ZoneInfo("America/New_York"), time(9, 30), time(16, 0))}
CURRENCY_CALENDAR = {"KRW": "XKRX", "USD": "XNYS"}
# 시장가 매수가 불리하게 체결되고 수수료가 붙을 여유
PRICE_BUFFER = Decimal("1.01")
# 국내 주식(유가증권·코스닥 공통)의 호가 단위: (이 가격 미만, 단위). ETF·ETN은 규정이 달라 적용하지 않는다
KR_STOCK_TICKS = ((2_000, 1), (5_000, 5), (20_000, 10), (50_000, 50), (200_000, 100), (500_000, 500))
KR_STOCK_MAX_TICK = 1_000


@dataclass(frozen=True)
class Quote:
    price: Decimal
    currency: str
    trade_date: date
    source: str | None
    synthetic: bool
    # 최근 20거래일 평균 거래량. None이면 확인하지 못함
    avg_volume: Decimal | None = None
    # stock | etf 등. None이면 확인하지 못함
    asset_type: str | None = None


@dataclass(frozen=True)
class Limits:
    version: int
    max_order_amount: Decimal
    max_position_amount: Decimal
    max_daily_loss: Decimal
    max_daily_buy_orders: int
    max_quote_age_days: int
    require_market_hours: bool
    # None이면 적용하지 않는 선택 한도
    max_volume_ratio: Decimal | None = None
    max_total_loss: Decimal | None = None


@dataclass(frozen=True)
class Request:
    instrument_id: str
    side: str
    quantity: int
    limit_price: Decimal | None
    policy_version: int


@dataclass(frozen=True)
class State:
    """검증 시점의 계좌와 시장 상태."""

    now: datetime
    currency: str
    kill_switch: bool
    blocked_reason: str | None
    # 미체결 매수에 묶인 금액을 뺀 현금, 미체결 매도를 뺀 보유 수량
    available_cash: Decimal
    held: int
    sellable: int
    # 이 종목의 미체결 매수 금액
    pending_buy_amount: Decimal
    same_side_open: bool
    unresolved_order: bool
    buys_today: int
    realized_loss_today: Decimal
    allow_synthetic: bool
    quote: Quote | None
    # None이면 거래일 여부를 확인하지 못함
    is_session: bool | None
    # 시작 금액 대비 총손실(평가손실 포함). None이면 보유 종목의 시세를 확인하지 못함
    total_loss: Decimal | None = None


def exchange_of(instrument_id: str) -> tuple[str, str] | None:
    return EXCHANGES.get(instrument_id.partition(":")[0])


def in_market_hours(calendar: str, now: datetime) -> bool:
    tz, opens, closes = MARKET_HOURS[calendar]
    return opens <= now.astimezone(tz).time() < closes


def kr_stock_tick(price: Decimal) -> int:
    return next((tick for below, tick in KR_STOCK_TICKS if price < below), KR_STOCK_MAX_TICK)


def quote_age(quote: Quote, calendar: str, now: datetime) -> int:
    """시세 기준일에서 거래소 현지 날짜까지 지난 일수. 음수면 미래 날짜라 믿을 수 없다."""
    return (now.astimezone(MARKET_HOURS[calendar][0]).date() - quote.trade_date).days


def reserve_price(limit_price: Decimal | None, quote: Quote) -> Decimal:
    """매수 한 주에 필요하다고 보는 금액. 지정가면 그 가격보다 비싸게 체결되지 않는다."""
    return (limit_price if limit_price is not None else quote.price) * PRICE_BUFFER


def check(request: Request, limits: Limits | None, state: State) -> list[dict[str, Any]]:
    """위반 목록. 비어 있으면 통과."""
    found: list[dict[str, Any]] = []

    def deny(code: str, message: str) -> None:
        found.append({"code": code, "message": message})

    buying = request.side == "buy"
    exchange = exchange_of(request.instrument_id)
    if state.kill_switch:
        deny("kill_switch", "kill switch is engaged")
    if exchange is None or exchange[0] != state.currency:
        deny("instrument_not_allowed", f"{request.instrument_id} cannot be traded in a {state.currency} account")
        return found
    if limits is None:
        deny("no_active_policy", f"no approved risk policy for {state.currency}")
        return found
    if request.policy_version != limits.version:
        deny("policy_version_mismatch", f"active policy is v{limits.version}")
    if state.same_side_open:
        deny("duplicate_open_order", "an open order already exists for this instrument and side")
    if limits.require_market_hours:
        if state.is_session is None:
            deny("calendar_unavailable", "cannot confirm that the market is open")
        elif not state.is_session or not in_market_hours(exchange[1], state.now):
            deny("market_closed", "market is closed")

    if not buying and request.quantity > state.sellable:
        deny("insufficient_position", f"sellable quantity is {state.sellable}")

    quote = state.quote
    if quote is None:
        deny("quote_unavailable", "cannot confirm the current price")
        return found
    if quote.currency != state.currency:
        deny("quote_currency", f"quote is in {quote.currency}")
        return found
    if quote.synthetic and not state.allow_synthetic:
        deny("synthetic_quote", "synthetic price is not allowed for this account")
    if request.limit_price is not None and quote.currency == "KRW" and quote.asset_type == "stock":
        tick = kr_stock_tick(request.limit_price)
        if request.limit_price % tick:
            deny("invalid_tick", f"limit price must be a multiple of {tick}")
    age = quote_age(quote, exchange[1], state.now)
    if not 0 <= age <= limits.max_quote_age_days:
        deny("stale_quote", f"price is from {quote.trade_date.isoformat()} ({age} days)")
    if not buying:
        return found

    if state.blocked_reason:
        deny("account_blocked", state.blocked_reason)
    if state.unresolved_order:
        deny("unresolved_order", "a submitted order has no confirmed result yet")
    price = reserve_price(request.limit_price, quote)
    amount = price * request.quantity
    if amount > limits.max_order_amount:
        deny("max_order_amount", f"{amount:.2f} exceeds {limits.max_order_amount:.2f}")
    exposure = max(quote.price, price) * state.held + state.pending_buy_amount + amount
    if exposure > limits.max_position_amount:
        deny("max_position_amount", f"{exposure:.2f} exceeds {limits.max_position_amount:.2f}")
    if amount > state.available_cash:
        deny("insufficient_cash", f"{amount:.2f} exceeds available {state.available_cash:.2f}")
    if state.buys_today >= limits.max_daily_buy_orders:
        deny("max_daily_buy_orders", f"already {state.buys_today} buy orders today")
    if state.realized_loss_today >= limits.max_daily_loss:
        deny("max_daily_loss", f"realized loss today is {state.realized_loss_today:.2f}")
    if limits.max_volume_ratio is not None:
        if quote.avg_volume is None:
            deny("liquidity_unavailable", "cannot confirm the average volume")
        elif request.quantity > quote.avg_volume * limits.max_volume_ratio:
            deny("max_volume_ratio", f"{request.quantity} exceeds {limits.max_volume_ratio:.2%} of average volume {quote.avg_volume:.0f}")
    if limits.max_total_loss is not None:
        if state.total_loss is None:
            deny("valuation_unavailable", "cannot value every holding")
        elif state.total_loss >= limits.max_total_loss:
            deny("max_total_loss", f"total loss is {state.total_loss:.2f}")
    return found
