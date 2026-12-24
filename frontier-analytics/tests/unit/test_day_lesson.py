"""단타 규칙 학습 테스트: 뚜렷이 나은 규칙으로만 바꾸고, 잃으면 줄이거나 멈추며, 위험 한도는 바꾸지 않는다."""

import random

from frontier_analytics.paper_trading import day_lesson
from frontier_analytics.paper_trading.day_trade import DayTrade


def _days(count, edges=None, seed=1, noise=0.003):
    rng = random.Random(seed)
    result = {}
    for n in range(count):
        common = rng.gauss(0, noise)
        result[f"2026-{n:04}"] = {v: common + rng.gauss((edges or {}).get(v, 0.0), noise / 2) for v in day_lesson.VARIANTS}
    return result


def test_starts_small_and_waits_for_enough_days():
    plan = day_lesson.decide(_days(19, {"early": 0.01}), None)
    assert (plan["variant"], plan["size"], plan["reason"]) == ("base", 0.5, "learning")


def test_switches_only_to_a_clearly_better_rule():
    plan = day_lesson.decide(_days(40, {"early": 0.003}), "base")
    assert (plan["variant"], plan["reason"], plan["size"]) == ("early", "switched", 1.0)
    switched = sum(day_lesson.decide(_days(40, seed=s), "base")["reason"] == "switched" for s in range(100))
    # 차이가 없으면 거의 바꾸지 않는다
    assert switched <= 10


def test_losing_rules_shrink_then_stop_and_can_come_back():
    losing = {v: -0.004 for v in day_lesson.VARIANTS}
    stopped = day_lesson.decide(_days(40, losing), "base")
    assert (stopped["size"], stopped["reason"]) == (0.0, "stopped")
    later = _days(40, losing) | {f"2027-{k}": v for k, v in _days(120, {v: 0.004 for v in day_lesson.VARIANTS}, seed=2).items()}
    assert day_lesson.decide(later, "base")["size"] == 1.0


def test_size_never_grows_and_limits_never_change():
    rules = DayTrade(risk_per_trade="0.2", max_position=8, max_positions=2, daily_loss="0.8")
    guarded = ("risk_per_trade", "max_position", "max_positions", "max_trades", "daily_loss", "monthly_loss", "loss_streak", "exit_at")
    for name in day_lesson.VARIANTS:
        changed = day_lesson.apply(rules, name)
        assert all(getattr(changed, key) == getattr(rules, key) for key in guarded), name
        assert day_lesson.decide(_days(60, {name: 0.02}), name)["size"] <= 1.0
    assert set(day_lesson.LABELS) == set(day_lesson.VARIANTS)


def test_days_without_bars_are_ignored():
    days = _days(19) | {"2025-0001": {}}
    assert day_lesson.decide(days, "base")["days"] == 19 and len(day_lesson.table(days)) == len(day_lesson.VARIANTS)
