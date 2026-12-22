"""판단 평가 순수 규칙 (DB 없이 테스트 가능): 평가 가격 확인, 수익률·적중 계산, 직원·검토자별 집계.

수익률은 판단 당시 알 수 있었던 종가 대비 가격 변화다. 액면분할 등은 반영하고 비용·배당은 반영하지 않는다. 적중 여부는 가격 방향만 보고,
시장 전체 움직임을 뺀 값은 초과 수익률로 따로 집계한다. 표본이 적을 때 직원 능력으로 해석하지 않는다.
"""

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any

# 행동별 방향: 매수는 가격 상승, 매도는 하락이 맞은 판단
DIRECTION = {"BUY": 1, "ADD": 1, "SELL": -1}
# 시장 기준 ETF: KODEX 200, SPDR S&P 500 (analytics 일일 수집이 함께 받는다)
BENCHMARKS = {"XKRX": "XKRX:069500", "XKOS": "XKRX:069500", "XNAS": "ARCX:SPY", "XNYS": "ARCX:SPY", "XASE": "ARCX:SPY",
              "ARCX": "ARCX:SPY"}
# 평가 시점의 최신 일봉이 이보다 오래됐으면 아직 수집되지 않은 것으로 본다
MAX_STALE_DAYS = 5


@dataclass(frozen=True)
class Quote:
    close: Decimal
    trade_date: date
    source: str
    synthetic: bool


@dataclass(frozen=True)
class Scored:
    """집계 입력: 평가된 판단 1건."""

    employee_id: str
    reviewer_id: str | None
    rejected: bool
    action: str
    horizon_days: int
    price_return: Decimal
    hit: bool | None
    confidence: Decimal | None
    market_return: Decimal | None = None


def parse_quote(context: dict[str, Any] | None) -> Quote | None:
    """analytics Market Context에서 종가를 꺼낸다. 필요한 값이 없으면 None."""
    try:
        close = Decimal(str(context["indicators"]["close"]))
        quote = Quote(close, date.fromisoformat(context["last_trade_date"]), context["data_source"], bool(context["synthetic"]))
    except (KeyError, TypeError, ValueError, InvalidOperation):
        return None
    return quote if close.is_finite() and close > 0 and quote.source else None


def usable_later_quote(base: Quote, context: dict[str, Any]) -> Quote | None:
    """평가에 쓸 수 있는 이후 가격인지 확인한다: 같은 출처, 판단일 이후 거래일, 오래되지 않은 일봉."""
    later = parse_quote(context)
    if later is None or later.source != base.source or later.trade_date <= base.trade_date:
        return None
    stale = context.get("staleness_days")
    return later if stale is not None and stale <= MAX_STALE_DAYS else None


def rebase(base: Quote, later: Quote, adjustments: Any) -> Quote:
    """판단일과 평가일 사이에 액면분할 등이 있었으면 기준 종가를 평가일 기준으로 맞춘다."""
    close = base.close
    for item in adjustments or []:
        if base.trade_date < date.fromisoformat(item["ex_date"]) <= later.trade_date:
            close *= Decimal(str(item["ratio"]))
    return replace(base, close=close)


def score(action: str, base: Quote, later: Quote) -> tuple[Decimal, bool | None]:
    """반환: (가격 수익률, 적중 여부). 가격이 그대로면 방향 판단은 틀린 것으로 본다."""
    change = (later.close / base.close - 1).quantize(Decimal("0.000001"))
    direction = DIRECTION.get(action)
    return change, None if direction is None else change * direction > 0


def market_return(base: Quote, later: Quote, start: dict[str, Any], end: dict[str, Any]) -> Decimal | None:
    """판단에 쓴 두 거래일과 출처가 정확히 같은 기준 ETF 가격이 있을 때만 수익률을 준다."""
    first, last = parse_quote(start), parse_quote(end)
    if first is None or last is None:
        return None
    if any((a.trade_date, a.source, a.synthetic) != (b.trade_date, b.source, b.synthetic) for a, b in ((first, base), (last, later))):
        return None
    return score("HOLD", rebase(first, last, end.get("price_adjustments")), last)[0]


def _mean(values: list[Decimal]) -> float | None:
    return round(float(sum(values) / len(values)), 6) if values else None


def summarize(rows: Iterable[Scored]) -> dict[str, list[dict[str, Any]]]:
    """직원별(제안한 판단)·검토자별(승인·거절한 판단) 집계. 방향 수익률은 매도면 부호를 뒤집은 값이다."""
    by_employee: dict[tuple[str, int], list[Scored]] = defaultdict(list)
    by_reviewer: dict[tuple[str, int], list[Scored]] = defaultdict(list)
    for row in rows:
        by_employee[(row.employee_id, row.horizon_days)].append(row)
        if row.reviewer_id and row.action in DIRECTION:
            by_reviewer[(row.reviewer_id, row.horizon_days)].append(row)

    def directional(items: list[Scored]) -> list[Decimal]:
        return [r.price_return * DIRECTION[r.action] for r in items if r.action in DIRECTION]

    employees = []
    for (employee_id, horizon), items in sorted(by_employee.items()):
        judged = [r for r in items if r.hit is not None]
        compared = [r for r in judged if r.market_return is not None]
        rated = [r for r in judged if r.confidence is not None]
        employees.append({
            "employee_id": employee_id, "horizon_days": horizon, "evaluated": len(items), "directional": len(judged),
            "hit_rate": round(sum(r.hit for r in judged) / len(judged), 4) if judged else None,
            "avg_directional_return": _mean(directional(items)),
            "market_compared": len(compared),
            "avg_directional_excess_return": _mean(
                [(r.price_return - r.market_return) * DIRECTION[r.action] for r in compared]),
            # 확신도와 실제 적중의 차이 제곱 평균 (0이 가장 좋고, 항상 0.5라고 하면 0.25)
            "brier_score": _mean([(r.confidence - int(r.hit)) ** 2 for r in rated]),
        })
    reviewers = []
    for (reviewer_id, horizon), items in sorted(by_reviewer.items()):
        approved, rejected = [r for r in items if not r.rejected], [r for r in items if r.rejected]
        reviewers.append({
            "reviewer_id": reviewer_id, "horizon_days": horizon,
            "approved": len(approved), "approved_avg_directional_return": _mean(directional(approved)),
            # 음수면 손실이 났을 판단을 막은 것이다
            "rejected": len(rejected), "rejected_avg_directional_return": _mean(directional(rejected)),
        })
    return {"employees": employees, "reviewers": reviewers}
