"""단타 규칙의 학습: 날마다 규칙 여러 벌을 같은 1분봉으로 함께 돌려 보고, 뚜렷이 나은 쪽으로 바꾼다. AI를 쓰지 않는 통계 계산이다.

- 바꾸는 것은 언제 사고 어디서 팔지뿐이다(VARIANTS). 거래당·하루·한 달 손실 한도와 종목당 금액은 배워도 바뀌지 않는다.
- 규칙마다 그날 수익률(단타 몫 기준, 비용 뺌)을 남긴다. 계좌가 실제로 쓴 규칙도 그중 하나다.
- 지금 규칙보다 나은 규칙은 같은 날끼리의 차이로 견준다. 여러 벌을 견주므로 t값 SWITCH_T를 넘어야 바꾼다.
- 금액은 size배로만 줄인다. 배우는 초반과 성적이 나쁠 때는 작게, 뚜렷이 잃으면 0으로 두고 가상으로만 계속 돌린다. 1배를 넘지 않는다.
"""

import math
from collections.abc import Mapping, Sequence
from decimal import Decimal
from typing import Any

from frontier_analytics.backtest.engine import CostModel
from frontier_analytics.paper_trading.day_trade import DayTrade, Minute, simulate_day

BASE = "base"
VARIANTS: dict[str, dict[str, Any]] = {
    BASE: {}, "early": {"range_minutes": 15}, "late": {"range_minutes": 60}, "more_volume": {"volume_ratio": "3"},
    "tight_stop": {"stop_max": "1"}, "near_target": {"reward": "1.5"}, "far_target": {"reward": "3"},
    "morning": {"entry_until": "10:30"}, "strong_market": {"market_floor": "0"},
    "early_volume": {"range_minutes": 15, "volume_ratio": "3"}, "tight_far": {"stop_max": "1", "reward": "3"},
}
LABELS = {
    BASE: "기본 (30분 최고가 돌파)", "early": "15분 최고가 돌파", "late": "60분 최고가 돌파", "more_volume": "거래량 3배일 때만",
    "tight_stop": "손절 1%", "near_target": "목표가 가깝게 (손절의 1.5배)", "far_target": "목표가 멀게 (손절의 3배)",
    "morning": "10시 30분까지만 매수", "strong_market": "오르는 장에서만", "early_volume": "15분 돌파, 거래량 3배",
    "tight_far": "손절 1%, 목표가 멀게",
}
# 규칙을 바꾸거나 금액을 다 쓰기 전에 필요한 날 수, 바꾸는 데 필요한 t값, 멈추는 t값
LEARN_DAYS, SWITCH_T, STOP_T = 20, 2.5, -2.0
KEEP_DAYS = 250
START_SIZE, POOR_SIZE = 0.5, 0.25
# 규칙끼리 견줄 때 쓰는 기준 자본 (수익률만 남긴다)
CAPITAL = Decimal(10_000_000)


def apply(rules: DayTrade, variant: str | None) -> DayTrade:
    """계좌의 규칙에 배운 변형을 덮는다. 위험 한도는 VARIANTS에 없으므로 그대로다."""
    return DayTrade(**{**rules.params, **VARIANTS.get(variant or BASE, {})})


def practice(bars: Mapping[str, Sequence[Minute]], rules: DayTrade, costs: CostModel) -> dict[str, float]:
    """하루치 분봉으로 모든 규칙을 돌린 수익률."""
    return {name: round(float(simulate_day(bars, CAPITAL, apply(rules, name), costs, final=True).pnl / CAPITAL), 8) for name in VARIANTS}


def _t(values: list[float]) -> float:
    if len(values) < 2:
        return 0.0
    mean = sum(values) / len(values)
    spread = math.sqrt(sum((v - mean) ** 2 for v in values) / (len(values) - 1))
    return mean / (spread / math.sqrt(len(values))) if spread else 0.0


def decide(days: Mapping[str, Mapping[str, float]], current: str | None) -> dict[str, Any]:
    """지금까지의 기록으로 다음 날 쓸 규칙과 금액 배수를 정한다."""
    current = current if current in VARIANTS else BASE
    # 분봉이 없어 빈 날은 세지 않는다
    days = {key: value for key, value in days.items() if value}
    chosen, reason = current, "learning"
    if len(days) >= LEARN_DAYS:
        reason = "kept"
        better = {name: _t([day[name] - day[current] for day in days.values() if name in day and current in day])
                  for name in VARIANTS if name != current}
        best = max(better, key=lambda name: better[name])
        if better[best] >= SWITCH_T:
            chosen, reason = best, "switched"
    own = [day[chosen] for day in days.values() if chosen in day]
    mean, score = (sum(own) / len(own) if own else 0.0), _t(own)
    if len(days) < LEARN_DAYS:
        size = START_SIZE
    else:
        size = 0.0 if score <= STOP_T else 1.0 if mean > 0 else POOR_SIZE
    return {"variant": chosen, "label": LABELS[chosen], "size": size, "reason": "stopped" if size == 0 else reason, "days": len(days),
            "mean": mean, "t": score}


def table(days: Mapping[str, Mapping[str, float]]) -> list[dict[str, Any]]:
    """화면에 보여 줄 규칙별 성적 (좋은 순)."""
    rows = []
    for name in VARIANTS:
        values = [day[name] for day in days.values() if name in day]
        if values:
            rows.append({"variant": name, "label": LABELS[name], "mean": sum(values) / len(values),
                         "total": math.prod(1 + v for v in values) - 1, "worst": min(values)})
    return sorted(rows, key=lambda row: -row["mean"])
