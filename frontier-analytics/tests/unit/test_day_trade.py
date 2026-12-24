"""단타 규칙의 하루 계산 테스트: 진입 조건, 손절·목표가·마감 정리, 수량과 위험 한도, 하루 손실 한도, 앞부분 결과가 바뀌지 않는 것."""

from decimal import Decimal

import pytest

from frontier_analytics.backtest.engine import CostModel
from frontier_analytics.paper_trading.day_trade import DayTrade, Minute, simulate_day

FREE = CostModel(commission_bps=Decimal(0), slippage_bps=Decimal(0), sell_tax_bps=Decimal(0))
REAL = CostModel()
OPEN = 540
EQUITY = Decimal(10_000_000)


def bar(minute, open_, close=None, high=None, low=None, volume=1000):
    close = open_ if close is None else close
    return Minute(minute, Decimal(open_), Decimal(high or max(open_, close)), Decimal(low or min(open_, close)), Decimal(close), volume)


def day(after, first=30):
    """첫 30분은 10,000~10,100 사이에서 움직이고, 그 뒤는 after(분 → 봉)를 따른다. 없는 분은 10,050에서 조용하다."""
    rows = [bar(OPEN + n, 10_050, high=10_100, low=10_000) for n in range(first)]
    return rows + [after.get(m) or bar(m, 10_050, volume=500) for m in range(OPEN + first, 930)]


def breakout(at=OPEN + 31):
    """at에 거래량과 함께 첫 구간 고가를 넘고, 다음 봉 시가는 10,200이다."""
    return {at: bar(at, 10_050, 10_200, volume=5000), at + 1: bar(at + 1, 10_200)}


def run(bars, rules=None, costs=FREE, **kwargs):
    # 수량을 정하는 다른 규칙을 보려고 종목당 상한은 넉넉히 둔다. 상한 자체는 따로 시험한다
    return simulate_day({"XKRX:000010": bars} if isinstance(bars, list) else bars, EQUITY, rules or DayTrade(max_position=20), costs, final=True, **kwargs)


def test_buys_the_bar_after_a_breakout_and_sizes_by_risk():
    result = run(day(breakout()))
    buy = result.fills[0]
    assert (buy.side, buy.minute, buy.price) == ("buy", OPEN + 32, Decimal(10_200))
    # 손절가는 첫 구간 저가(10,000)와 2% 아래(9,996) 가운데 가까운 쪽
    assert buy.stop == Decimal(10_000) and buy.target == Decimal(10_600)
    # 잃을 수 있는 돈 30,000원 ÷ 손절 폭 200원 = 150주. 직전 5분 거래량의 5%(350주) 안쪽
    assert buy.quantity == 150


def test_no_entry_without_volume_or_after_the_entry_window():
    quiet = {OPEN + 31: bar(OPEN + 31, 10_050, 10_200, volume=1000), OPEN + 32: bar(OPEN + 32, 10_200)}
    assert run(day(quiet)).fills == []
    assert run(day(breakout(at=13 * 60))).fills == []
    assert len(run(day(breakout(at=13 * 60 - 1))).fills) == 2


def test_stop_loss_costs_at_most_the_risk_budget():
    after = breakout() | {OPEN + 40: bar(OPEN + 40, 10_100, 9_950, low=9_900)}
    result = run(day(after), costs=REAL)
    sell = result.fills[1]
    assert (sell.reason, sell.minute) == ("stop", OPEN + 40)
    # 비용을 넣어도 자본의 0.3%보다 조금 더 잃는 정도다 (호가 한 칸의 오차)
    assert Decimal(-33_000) < result.pnl < 0


def test_a_gap_through_the_stop_sells_at_the_open():
    after = breakout() | {OPEN + 40: bar(OPEN + 40, 9_800, 9_700)}
    sell = run(day(after)).fills[1]
    assert (sell.reason, sell.price) == ("stop", Decimal(9_800))


def test_target_is_sold_at_the_target_price_and_stop_wins_a_tie():
    hit = breakout() | {OPEN + 40: bar(OPEN + 40, 10_300, 10_650, high=10_700)}
    sell = run(day(hit)).fills[1]
    assert (sell.reason, sell.price) == ("target", Decimal(10_600))
    both = breakout() | {OPEN + 40: bar(OPEN + 40, 10_300, 10_300, high=10_700, low=9_900)}
    assert run(day(both)).fills[1].reason == "stop"


def test_stop_moves_to_break_even_after_one_risk_of_gain():
    held = {m: bar(m, 10_300) for m in range(OPEN + 33, OPEN + 45)}
    after = breakout() | held | {OPEN + 40: bar(OPEN + 40, 10_300, 10_400, high=10_450), OPEN + 45: bar(OPEN + 45, 10_300, 10_150, low=10_100)}
    sell = run(day(after)).fills[1]
    assert (sell.reason, sell.price) == ("stop", Decimal(10_200))


def test_everything_is_sold_before_the_close():
    result = run(day(breakout()))
    sell = result.fills[1]
    assert (sell.reason, sell.minute) == ("close", 15 * 60 + 15)
    assert result.open_positions == 0


def test_end_of_data_closes_what_is_left_only_when_final():
    bars = [b for b in day(breakout()) if b.minute < OPEN + 60]
    assert run(bars).fills[-1].reason == "end_of_data"
    live = simulate_day({"XKRX:000010": bars}, EQUITY, DayTrade(), FREE, final=False)
    assert [f.side for f in live.fills] == ["buy"] and live.open_positions == 1


def test_one_entry_per_stock_per_day():
    after = breakout() | {OPEN + 40: bar(OPEN + 40, 10_100, 9_950, low=9_900)} | {
        OPEN + 60: bar(OPEN + 60, 10_050, 10_300, volume=5000), OPEN + 61: bar(OPEN + 61, 10_300)}
    assert [f.side for f in run(day(after)).fills] == ["buy", "sell"]


def test_daily_loss_limit_sells_everything_and_stops():
    # 세 종목을 같은 때에 사고 모두 1.5% 빠지면 하루 한도(1%)를 넘는다
    falling = breakout() | {m: bar(m, 10_060, 10_060) for m in range(OPEN + 33, OPEN + 36)}
    late = {OPEN + 100: bar(OPEN + 100, 10_050, 10_200, volume=5000), OPEN + 101: bar(OPEN + 101, 10_200)}
    rules = DayTrade(risk_per_trade=1, daily_loss=1, max_position=20, max_positions=5)
    bars = {f"XKRX:00001{n}": day(falling) for n in range(5)} | {"XKRX:000020": day(late)}
    result = run(bars, rules)
    assert result.halted == "daily_loss"
    sells = [f for f in result.fills if f.side == "sell"]
    assert len(sells) == 5 and {f.reason for f in sells} == {"daily_loss"}
    # 멈춘 뒤에 나온 신호는 사지 않는다
    assert "XKRX:000020" not in {f.instrument_id for f in result.fills}
    assert result.pnl > -EQUITY * Decimal("0.02")


def test_two_losses_in_a_row_stop_new_entries():
    lose = breakout() | {OPEN + 40: bar(OPEN + 40, 10_100, 9_950, low=9_900)}
    second = breakout(at=OPEN + 50) | {OPEN + 60: bar(OPEN + 60, 10_100, 9_950, low=9_900)}
    third = breakout(at=OPEN + 80)
    result = run({"XKRX:000010": day(lose), "XKRX:000020": day(second), "XKRX:000030": day(third)})
    assert result.halted == "loss_streak" and len(result.trades) == 2


def test_blocked_day_trades_nothing():
    result = run(day(breakout()), blocked="monthly_loss")
    assert result.fills == [] and result.halted == "monthly_loss"


def test_position_limits():
    bars = {f"XKRX:0000{n}0": day(breakout()) for n in range(1, 6)}
    result = run(bars)
    assert len([f for f in result.fills if f.side == "buy"]) == 3
    # 한 종목에 자본의 20%까지만
    tight = run(day(breakout()), DayTrade(risk_per_trade=1, stop_max="0.5"))
    assert tight.fills[0].price * tight.fills[0].quantity <= EQUITY * Decimal("0.1")
    capped = run(day(breakout()), DayTrade(risk_per_trade=1), position_cap=Decimal(300_000))
    assert 0 < capped.fills[0].price * capped.fills[0].quantity <= 300_000


def test_earlier_fills_do_not_change_when_more_bars_arrive():
    after = breakout() | {OPEN + 40: bar(OPEN + 40, 10_300, 10_650, high=10_700)} | {
        OPEN + 90: bar(OPEN + 90, 10_050, 10_300, volume=5000), OPEN + 91: bar(OPEN + 91, 10_300)}
    bars = {"XKRX:000010": day(after), "XKRX:000020": day(breakout(at=OPEN + 70))}
    whole = simulate_day(bars, EQUITY, DayTrade(), REAL, final=False).fills
    for cut in range(OPEN + 30, 930, 7):
        part = simulate_day({i: [b for b in rows if b.minute <= cut] for i, rows in bars.items()}, EQUITY, DayTrade(), REAL, final=False).fills
        assert part == [f for f in whole if f.minute <= cut]


def test_late_open_moves_the_first_range():
    rows = [Minute(b.minute + 60, b.open, b.high, b.low, b.close, b.volume) for b in day(breakout()) if b.minute + 60 < 930]
    assert run(rows).fills[0].minute == OPEN + 60 + 32


@pytest.mark.parametrize("bad", [
    {"risk_per_trade": 2}, {"daily_loss": 5}, {"monthly_loss": 20}, {"max_position": 50}, {"max_positions": 9}, {"watch": 500},
    {"exit_at": "15:25"}, {"entry_until": "15:20"}, {"risk_per_trade": 1, "daily_loss": "0.5"}, {"max_trades": 2.5}, {"unknown": 1},
])
def test_dangerous_rules_are_refused(bad):
    with pytest.raises((ValueError, TypeError)):
        DayTrade(**bad)


def test_rules_round_trip_through_params():
    rules = DayTrade(risk_per_trade="0.5", minute_source="fixture-synthetic")
    assert DayTrade(**rules.params) == rules


def test_weak_market_day_blocks_new_entries():
    sinking = [bar(m, 10_050, 10_050 - (m - OPEN) * 3 if m > OPEN else 10_050, volume=500) for m in range(OPEN, 930)]
    bars = {"XKRX:000010": day(breakout(at=OPEN + 60)), "XKRX:000020": sinking, "XKRX:000030": sinking}
    result = run(bars)
    assert result.fills == [] and result.weak_market == 1 and result.market_change < Decimal("-0.5")
    assert [f.side for f in run(bars, DayTrade(market_floor=-5)).fills] == ["buy", "sell"]


def test_a_crash_that_skips_the_stop_still_loses_little():
    """손절가를 건너뛰고 하한가 근처에서 열려도, 넣은 금액이 작아 계좌 전체로는 1% 안이다."""
    crash = breakout() | {OPEN + 40: bar(OPEN + 40, 7_200, 7_100)}
    result = run(day(crash), DayTrade(), REAL, position_cap=EQUITY * Decimal("0.03"))
    assert result.fills[1].price < 7_200 and -EQUITY * Decimal("0.01") < result.pnl < 0
