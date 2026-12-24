"""이슈별 대응표 계산 테스트: 심어 둔 움직임에 맞는 매도 방법을 고르는지, 우연한 이슈를 버리는지, 미래를 보지 않는지."""

import numpy as np
import pytest

from frontier_analytics.pattern_research import issues
from frontier_analytics.pattern_research.engine import Panel

DAYS, STOCKS = 1500, 120
SPLIT = 900
YEARS = np.repeat(np.arange(2020, 2026), 250)


def _market(seed=1, noise=0.012, effects=None, rate=0.01):
    """무작위로 움직이는 시장. effects: 이름 → (사는 날부터의 하루 수익 목록, 산 날 장중 수익). 이슈는 사는 날 행에 둔다."""
    rng = np.random.default_rng(seed)
    overnight, intraday = rng.normal(0, noise / 3, (DAYS, STOCKS)), rng.normal(0.0002, noise, (DAYS, STOCKS))
    fired = {}
    for name, path in (effects or {}).items():
        mask = rng.random((DAYS, STOCKS)) < rate
        fired[name] = mask
        for step, gain in enumerate(path):
            intraday[step:] += mask[:DAYS - step] * gain
    close = 10_000 * np.exp(np.cumsum(overnight + intraday, axis=0))
    opened = close / np.exp(intraday)
    high, low = np.maximum(opened, close) * 1.001, np.minimum(opened, close) * 0.999
    return Panel(opened, high, low, close, np.full(close.shape, 1e6), np.full(close.shape, 0.0005)), fired


def _build(panel, fired, live=None):
    entries, rehearsal = issues.build(panel, fired, np.ones(panel.open.shape, bool), SPLIT if live is None else 600, 0.0021, YEARS,
                                      issues.lag(issues.falling_market(panel, np.ones(panel.open.shape, bool)), 2), live)
    return {e["signal"]: e for e in entries}, rehearsal


def test_picks_the_exit_that_fits_each_issue():
    panel, fired = _market(effects={
        "one_day": [0.02, -0.004, -0.004, -0.004, -0.004],          # 산 날만 오르고 되돌린다
        "month": [0.0025] * 20 + [-0.004] * 10,                     # 20일 동안 오르고 내린다
        "bad": [-0.006] * 5,
        "nothing": [0.0],
    })
    found, rehearsal = _build(panel, fired)
    assert (found["one_day"]["exit"], found["one_day"]["grade"]) == ("day", "confirmed")
    assert (found["month"]["exit"], found["month"]["grade"]) == ("hold_20", "confirmed")
    assert found["bad"]["grade"] == "avoid"
    assert found["nothing"]["grade"] in ("rejected", "trial")
    assert found["one_day"]["holdout"]["mean"] == pytest.approx(0.02 - 0.0021 - 0.001, abs=0.003)
    assert rehearsal["trades"] > 100 and rehearsal["return"] > 0


def test_random_issues_are_almost_never_confirmed():
    confirmed = 0
    for seed in range(6):
        panel, fired = _market(seed=seed, effects={f"n{k}": [0.0] for k in range(6)})
        found, _ = _build(panel, fired)
        confirmed += sum(e["grade"] == "confirmed" for e in found.values())
    assert confirmed <= 1


def test_trend_exit_uses_the_close_and_sells_two_days_later():
    close = np.concatenate([np.linspace(100, 130, 40), np.full(20, 90.0)])[:, None] * np.ones((1, 3))
    panel = Panel(close.copy(), close * 1.01, close * 0.99, close.copy(), np.ones(close.shape))
    everyone = np.ones(close.shape, bool)
    trades = issues.simulate_exits(panel, everyone, everyone, 0.0)
    # 40번째 날 종가에 처음 꺾인다 → 42번째 날 시가에 판다. 20일째에 사면 상한(30일)보다 먼저다
    assert trades["sma"].exit[20, 0] == 42 and trades["momentum"].exit[20, 0] == 42
    assert trades["sma"].net[20, 0] == pytest.approx(90 / close[20, 0] - 1)
    # 오래 오르기만 하면 상한에 판다
    assert trades["sma"].exit[5, 0] == 5 + issues.TREND_CAP
    assert trades["hold_5"].exit[0, 0] == 5 and np.isnan(trades["hold_20"].net[45, 0])


def test_choice_does_not_look_at_the_holdout():
    panel, fired = _market(effects={"month": [0.0025] * 20, "one_day": [0.02, -0.01]})
    before, _ = _build(panel, fired)
    later = Panel(*(getattr(panel, k).copy() for k in ("open", "high", "low", "close", "volume")), panel.slippage)
    for name in ("open", "high", "low", "close"):
        getattr(later, name)[SPLIT:] = getattr(panel, name)[SPLIT:][::-1]
    after, _ = _build(later, fired)
    for name in fired:
        assert before[name]["exit"] == after[name]["exit"]
        assert before[name]["discovery"] == after[name]["discovery"]


def test_costs_are_charged_once():
    panel, _ = _market(noise=1e-9)
    everyone = np.ones(panel.open.shape, bool)
    trades = issues.simulate_exits(panel, everyone, everyone, 0.0021)
    for how, t in trades.items():
        assert np.nanmean(t.excess) == pytest.approx(-0.0021 - 0.001, abs=1e-6), how


def test_falling_market_only_buys_issues_that_earned_there():
    panel, fired = _market(effects={"month": [0.0025] * 20})
    # 200일마다 오르는 장과 내리는 장이 번갈아 온다. 이슈의 힘(하루 0.25%)이 내리는 장의 하락(하루 0.8%)보다 약하다
    drift = np.where((np.arange(DAYS) // 200) % 2 == 0, 0.004, -0.008)
    level = np.exp(np.cumsum(drift))[:, None]
    shifted = Panel(*(getattr(panel, k) * level for k in ("open", "high", "low", "close")), panel.volume, panel.slippage)
    found, rehearsal = _build(shifted, fired)
    entry = found["month"]
    assert entry["works_in"] == {"up": True, "down": False}
    falling = issues.falling_market(shifted, np.ones(panel.open.shape, bool))
    assert falling[350:400].all() and not falling[150:200].any()


LIVE = 1200


def _changing(before, after, seed=3):
    """LIVE부터 이슈의 힘이 바뀌는 시장."""
    old, fired = _market(seed=seed, effects={"x": before}, rate=0.02)
    new, _ = _market(seed=seed, effects={"x": after}, rate=0.02)
    ratio = old.close[LIVE - 1] / new.close[LIVE - 1]
    joined = (np.concatenate([getattr(old, k)[:LIVE], getattr(new, k)[LIVE:] * ratio]) for k in ("open", "high", "low", "close"))
    return Panel(*joined, old.volume, old.slippage), fired


def test_paper_trading_keeps_a_working_issue_and_stops_a_dead_one():
    works = [0.004] * 5
    same = _build(*_changing(works, works), live=LIVE)[0]["x"]
    assert same["grade"] == "confirmed" and same["change"] in (None, "grown", "shrunk", "exit") and same["size"] > 0.7
    dead = _build(*_changing(works, [-0.004] * 5), live=LIVE)[0]["x"]
    # 과거 근거는 그대로지만 모의매매에서 배운 것이 이긴다
    assert dead["grade"] == "confirmed" and dead["discovery"] == same["discovery"] and dead["holdout"] == same["holdout"]
    assert (dead["size"], dead["change"]) == (0.0, "paused") and dead["live"]["hold_5"]["mean"] < 0


def test_paper_trading_changes_how_to_sell():
    moved = _build(*_changing([0.0025] * 20, [0.025] + [-0.004] * 5), live=LIVE)[0]["x"]
    assert (moved["exit"], moved["exit_now"], moved["change"]) == ("hold_20", "day", "exit") and moved["size"] > 0


def test_paper_trading_promotes_an_issue_the_past_rejected():
    risen = _build(*_changing([0.0], [0.02]), live=LIVE)[0]["x"]
    assert risen["grade"] in ("rejected", "trial") and risen["grade_now"] == "trial" and risen["size"] > 0
    promoted = _build(*_changing([-0.002], [0.02]), live=LIVE)[0]["x"]
    assert (promoted["grade_now"], promoted["change"], promoted["exit_now"]) == ("trial", "promoted", "day")


def test_noise_in_paper_trading_does_not_promote():
    promoted = 0
    for seed in range(6):
        panel, fired = _market(seed=seed + 50, effects={f"n{k}": [0.0] for k in range(6)})
        promoted += sum(e["change"] == "promoted" for e in _build(panel, fired, live=LIVE)[0].values())
    assert promoted <= 1


def test_stop_loss_limits_the_damage():
    close = np.full((60, 2), 100.0)
    close[12:, 0] = 90.0  # 12번째 날 종가에 10% 빠지고 그 뒤 더 빠진다
    close[20:, 0] = 60.0
    panel = Panel(close.copy(), close * 1.01, close * 0.99, close.copy(), np.ones(close.shape))
    everyone = np.ones(close.shape, bool)
    trades = issues.simulate_exits(panel, everyone, everyone, 0.0)
    assert trades["stop"].exit[10, 0] == 14 and trades["stop"].net[10, 0] == pytest.approx(-0.1)
    assert trades["hold_20"].net[10, 0] == pytest.approx(-0.4)
    assert trades["stop"].exit[10, 1] == 30  # 빠지지 않으면 20거래일


def test_study_finds_which_stocks_suit_which_method():
    """작고 출렁이는 종목은 산 날만 오르고, 나머지는 20일 동안 오르는 이슈."""
    rng = np.random.default_rng(5)
    kinds = np.where(np.arange(STOCKS) < STOCKS // 2, 0, 3) * np.ones((DAYS, 1), int)
    overnight, intraday = rng.normal(0, 0.004, (DAYS, STOCKS)), rng.normal(0.0002, 0.012, (DAYS, STOCKS))
    fired = rng.random((DAYS, STOCKS)) < 0.015
    for step in range(20):
        path = np.where(kinds[: DAYS - step] == 0, 0.003, 0.025 if step == 0 else -0.003)
        intraday[step:] += fired[: DAYS - step] * path
    close = 10_000 * np.exp(np.cumsum(overnight + intraday, axis=0))
    opened = close / np.exp(intraday)
    panel = Panel(opened, np.maximum(opened, close) * 1.001, np.minimum(opened, close) * 0.999, close, np.ones(close.shape),
                  np.full(close.shape, 0.0005))
    everyone = np.ones(close.shape, bool)
    (entry,), _ = issues.build(panel, {"x": fired}, everyone, SPLIT, 0.0021, YEARS, np.zeros(DAYS, bool), None, kinds)
    assert entry["contexts"]["small_wild"]["exit"] == "day" and entry["contexts"]["small_wild"]["use"]
    assert entry["contexts"]["big_calm"]["exit"] in ("hold_20", "stop", "sma", "momentum")
    entry |= {"change": None}
    assert issues.context_exit(entry, "small_wild", "up") == ("day", "소형, 출렁임 큼")
    assert issues.context_exit(entry, "big_calm", "up")[0] == entry["contexts"]["big_calm"]["exit"]
    # 유형 연구가 없으면 전체 결과를, 어떤 방법으로도 이익이 없던 유형이면 사지 않는다
    assert issues.context_exit(entry, "big_wild", "up")[0] == entry["exit_now"] or entry["contexts"]["up"]["use"]
    entry["contexts"]["big_wild"] = {"exit": "day", "fits": False, "use": False}
    assert issues.context_exit(entry, "big_wild", "up") is None


def test_study_shows_gains_losses_path_and_examples():
    panel, fired = _market(effects={"month": [0.0025] * 20, "plain": [0.0]}, noise=0.02)
    found, _ = _build(panel, fired)
    entry = found["month"]
    path = [entry["path"][str(d)] for d in issues.PATH_DAYS]
    assert path == sorted(path) and path[-1] == pytest.approx(0.05, abs=0.02)
    hold, stop = found["plain"]["methods"]["hold_20"], found["plain"]["methods"]["stop"]
    assert hold["average_gain"] > 0 > hold["average_loss"] > hold["worst"]
    assert stop["worst"] > hold["worst"]  # 손절은 최악의 손실을 줄인다
    returns = [x["return"] for x in entry["examples"]]
    assert len(returns) == 6 and max(returns) > 0.1 and min(returns) < 0
    assert sum(entry["events_by_year"].values()) == entry["events"]


def _conditions(before, after, live=LIVE):
    panel, fired = _changing(before, after)
    found = issues.learn_conditions(panel, fired, np.ones(panel.open.shape, bool), 600, live)
    return {c["signal"]: c for c in found}["x"]


def test_conditions_are_learned_then_corrected_by_paper_trading():
    bad, good = [-0.003] * 20, [0.003] * 20
    assert (_conditions(bad, bad)["origin"], _conditions(bad, bad)["role"]) == ("avoid", "avoid")
    assert _conditions(good, good)["role"] == "prefer"
    # 과거에는 나빴지만 모의매매에서 좋아진 조건은 더 피하지 않는다
    turned = _conditions(bad, [0.006] * 20)
    assert turned["origin"] == "avoid" and turned["role"] is None and turned["live"]["mean"] > 0
    # 과거에는 아무 뜻이 없던 조건도 모의매매에서 뚜렷하면 쓴다
    assert _conditions([0.0], bad)["role"] == "avoid"


def test_meaningless_conditions_are_rarely_used():
    used = 0
    for seed in range(5):
        panel, fired = _market(seed=seed + 80, effects={f"n{k}": [0.0] for k in range(6)})
        used += sum(c["role"] is not None for c in issues.learn_conditions(panel, fired, np.ones(panel.open.shape, bool), 600, LIVE))
    assert used <= 3
