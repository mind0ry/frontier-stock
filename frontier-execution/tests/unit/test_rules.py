"""위험 규칙 단위 테스트: 항목별 거절, 확인 불가 시 거절, 매도에 적용되는 규칙과 제외되는 규칙."""

from dataclasses import replace
from datetime import date, datetime, timezone
from decimal import Decimal as D

import pytest

from frontier_execution.risk.rules import Limits, Quote, Request, State, check

# 2026-12-23(수) 10:00 KST
NOW = datetime(2026, 12, 23, 1, 0, tzinfo=timezone.utc)
QUOTE = Quote(D(1000), "KRW", date(2026, 12, 22), "kis", False)
LIMITS = Limits(3, D(100_000), D(200_000), D(50_000), 5, 4, True)
BUY = Request("XKRX:005930", "buy", 10, None, 3)
SELL = replace(BUY, side="sell")
STATE = State(now=NOW, currency="KRW", kill_switch=False, blocked_reason=None, available_cash=D(1_000_000), held=20,
              sellable=20, pending_buy_amount=D(0), same_side_open=False, unresolved_order=False, buys_today=0,
              realized_loss_today=D(0), allow_synthetic=False, quote=QUOTE, is_session=True)


def codes(request=BUY, limits=LIMITS, **state):
    return [v["code"] for v in check(request, limits, replace(STATE, **state))]


def test_valid_orders_pass():
    assert codes() == [] and codes(SELL) == []


@pytest.mark.parametrize(("code", "state"), [
    ("kill_switch", {"kill_switch": True}),
    ("duplicate_open_order", {"same_side_open": True}),
    ("calendar_unavailable", {"is_session": None}),
    ("market_closed", {"is_session": False}),
    ("market_closed", {"now": datetime(2026, 12, 23, 6, 30, tzinfo=timezone.utc)}),  # 15:30 정각
    ("quote_unavailable", {"quote": None}),
    ("quote_currency", {"quote": replace(QUOTE, currency="USD")}),
    ("synthetic_quote", {"quote": replace(QUOTE, synthetic=True)}),
    ("stale_quote", {"quote": replace(QUOTE, trade_date=date(2026, 12, 18))}),
    ("stale_quote", {"quote": replace(QUOTE, trade_date=date(2026, 12, 24))}),  # 미래 날짜
])
def test_rules_for_both_sides(code, state):
    assert codes(**state) == [code]
    assert codes(SELL, **state) == [code]


@pytest.mark.parametrize(("code", "state"), [
    ("account_blocked", {"blocked_reason": "mismatch"}),
    ("unresolved_order", {"unresolved_order": True}),
    ("max_position_amount", {"held": 195}),
    ("max_position_amount", {"held": 0, "pending_buy_amount": D(190_000)}),
    ("insufficient_cash", {"available_cash": D(10_099)}),
    ("max_daily_buy_orders", {"buys_today": 5}),
    ("max_daily_loss", {"realized_loss_today": D(50_000)}),
])
def test_risk_increasing_rules_do_not_stop_sells(code, state):
    assert codes(**state) == [code]
    assert codes(SELL, **state) == []


def test_order_size_and_policy():
    assert codes(replace(BUY, quantity=100)) == ["max_order_amount"]  # 가격 여유 1% 포함
    assert codes(replace(BUY, quantity=99)) == []
    # 지정가가 최근 가격보다 높으면 지정가로 계산한다
    assert codes(replace(BUY, limit_price=D(20_000))) == ["max_order_amount", "max_position_amount"]
    assert codes(limits=None) == ["no_active_policy"]
    assert codes(replace(BUY, policy_version=2)) == ["policy_version_mismatch"]
    assert codes(SELL, sellable=9) == ["insufficient_position"]


@pytest.mark.parametrize(("price", "valid"), [
    ("1999", True), ("1999.5", False), ("2000", True), ("2001", False), ("4995", True), ("5005", False), ("19990", True),
    ("20010", False), ("49950", True), ("50050", False), ("199900", True), ("200100", False), ("499500", True), ("500500", False),
    ("501000", True),
])
def test_kr_stock_limit_price_must_match_tick(price, valid):
    stock = {"quote": replace(QUOTE, asset_type="stock"), "sellable": 1}
    order = replace(SELL, quantity=1, limit_price=D(price))
    assert codes(order, **stock) == ([] if valid else ["invalid_tick"])
    # 규정을 확인하지 못한 종류는 막지 않는다
    for other in ("etf", None):
        assert codes(order, quote=replace(QUOTE, asset_type=other), sellable=1) == []


def test_optional_limits_apply_only_when_set():
    limits = replace(LIMITS, max_volume_ratio=D("0.01"), max_total_loss=D(30_000))
    good = {"quote": replace(QUOTE, avg_volume=D(1000)), "total_loss": D(29_999)}
    assert codes(limits=limits, **good) == []
    assert codes(replace(BUY, quantity=11), limits, **good) == ["max_volume_ratio"]
    assert codes(limits=limits, **{**good, "total_loss": D(30_000)}) == ["max_total_loss"]
    # 확인할 수 없으면 거절하고, 매도는 막지 않는다
    assert codes(limits=limits) == ["liquidity_unavailable", "valuation_unavailable"]
    assert codes(SELL, limits) == []


def test_instrument_must_match_account_currency():
    assert codes(replace(BUY, instrument_id="XNAS:AAPL")) == ["instrument_not_allowed"]
    assert codes(replace(BUY, instrument_id="XXXX:1")) == ["instrument_not_allowed"]
    # 15:00 UTC = 뉴욕 10:00
    us = {"currency": "USD", "quote": replace(QUOTE, currency="USD"), "now": datetime(2026, 12, 23, 15, tzinfo=timezone.utc)}
    assert codes(replace(BUY, instrument_id="XNAS:AAPL"), **us) == []
