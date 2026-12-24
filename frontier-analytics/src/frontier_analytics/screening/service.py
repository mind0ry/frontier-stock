"""저장된 일봉 전체에서 투자 후보를 거른다. 유동성·데이터 품질을 통과하지 못한 종목은 빼고 이유별 건수를 함께 돌려준다.

추천이 아니라 조사할 종목을 줄이는 도구다. as_of를 주면 그때까지 알 수 있었던 일봉만 쓰고,
지금은 상장폐지된 종목도 포함한다(생존 편향 방지).
"""

import math
from collections import Counter, defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from itertools import groupby
from typing import Any

from sqlalchemy import select, true
from sqlalchemy.orm import Session

from frontier_analytics.instruments.models import Instrument
from frontier_analytics.storage.adjustments import AdjustedBar, PriceAdjustment, apply
from frontier_analytics.storage.market_data import DailyBarRecord

BARS = 61
MIN_BARS = 21
# 하루 변동이 이보다 크면 반영되지 않은 분할이나 잘못된 값일 수 있다 (국내 가격제한폭은 30%)
JUMP = Decimal("0.5")
# 20일 평균 거래대금 하한의 기본값. 검증하지 않은 초기 가정이다
DEFAULT_MIN_VALUE = {"KRW": Decimal(1_000_000_000), "USD": Decimal(1_000_000)}


@dataclass(frozen=True)
class Criteria:
    currency: str
    min_avg_value: Decimal
    max_avg_value: Decimal | None = None
    min_volume_ratio: Decimal | None = None
    above_sma_60: bool = False
    max_staleness_days: int = 5
    include_flagged: bool = False


def measure(bars: Sequence[AdjustedBar]) -> dict[str, Any]:
    """날짜순 일봉(MIN_BARS개 이상)의 지표와 품질 표시."""
    closes, recent = [b.close for b in bars], bars[-20:]
    changes = [b / a - 1 if a > 0 else JUMP + 1 for a, b in zip(closes, closes[1:])]
    last20 = [float(c) for c in changes[-20:]]
    mean = sum(last20) / 20
    prior_volume = Decimal(sum(b.volume for b in bars[-21:-1])) / 20
    sma_60 = sum(closes[-60:]) / 60 if len(closes) >= 60 else None
    flags = []
    if any(b.volume == 0 for b in recent):
        flags.append("zero_volume")
    if any(abs(c) > JUMP for c in changes):
        flags.append("price_jump")
    return {
        "close": closes[-1],
        "avg_value_20": sum(b.close * b.volume for b in recent) / 20,
        "volume_ratio": bars[-1].volume / prior_volume if prior_volume else None,
        "return_20d": closes[-1] / closes[-21] - 1 if closes[-21] > 0 else None,
        "return_60d": closes[-1] / closes[-61] - 1 if len(closes) > 60 and closes[-61] > 0 else None,
        "close_vs_sma_60": closes[-1] / sma_60 - 1 if sma_60 else None,
        "volatility_20d_annualized": Decimal(str(math.sqrt(sum((c - mean) ** 2 for c in last20) / 19 * 252))),
        "quality_flags": flags,
    }


def _rejection(item: dict[str, Any], criteria: Criteria) -> str | None:
    if item["quality_flags"] and not criteria.include_flagged:
        return "quality"
    if item["avg_value_20"] < criteria.min_avg_value:
        return "illiquid"
    if criteria.max_avg_value is not None and item["avg_value_20"] > criteria.max_avg_value:
        return "filtered"
    if criteria.min_volume_ratio is not None and (item["volume_ratio"] is None or item["volume_ratio"] < criteria.min_volume_ratio):
        return "filtered"
    if criteria.above_sma_60 and (item["close_vs_sma_60"] is None or item["close_vs_sma_60"] <= 0):
        return "filtered"
    return None


def screen(
    session: Session, criteria: Criteria, sort: str, descending: bool, limit: int, as_of: datetime | None,
    synthetic_sources: tuple[str, ...], include_synthetic: bool,
) -> dict[str, Any]:
    now = as_of or datetime.now(timezone.utc)
    bar = DailyBarRecord
    latest = (
        select(bar.instrument_id, bar.trade_date, bar.open, bar.high, bar.low, bar.close, bar.volume, bar.available_at, bar.source)
        .where(bar.instrument_id == Instrument.instrument_id, bar.adjusted.is_(False), bar.available_at <= now)
        .order_by(bar.trade_date.desc())
        .limit(BARS)
    )
    if not include_synthetic:
        latest = latest.where(bar.source.not_in(synthetic_sources))
    recent = latest.correlate(Instrument).lateral()
    query = (select(Instrument.name, recent).join(recent, true())
             .where(Instrument.currency == criteria.currency, Instrument.asset_type == "stock")
             .order_by(recent.c.instrument_id, recent.c.trade_date))
    if as_of is None:
        query = query.where(Instrument.is_active)
    adjustments: dict[tuple[str, str], list[PriceAdjustment]] = defaultdict(list)
    for item in session.scalars(select(PriceAdjustment).join(Instrument).where(Instrument.currency == criteria.currency)):
        adjustments[item.instrument_id, item.source].append(item)

    excluded: Counter[str] = Counter()
    found, evaluated = [], 0
    for instrument_id, group in groupby(session.execute(query), key=lambda r: r.instrument_id):
        rows = list(group)
        evaluated += 1
        # 출처가 섞이면 가장 최근 일봉의 출처만 쓴다
        rows = [r for r in rows if r.source == rows[-1].source]
        source, staleness = rows[-1].source, (now.date() - rows[-1].trade_date).days
        if staleness > criteria.max_staleness_days:
            excluded["stale"] += 1
            continue
        if len(rows) < MIN_BARS:
            excluded["short_history"] += 1
            continue
        splits = [a for a in adjustments[instrument_id, source] if a.ex_date > rows[0].trade_date]
        item = measure(apply(rows, splits))
        if reason := _rejection(item, criteria):
            excluded[reason] += 1
            continue
        found.append({"instrument_id": instrument_id, "name": rows[-1].name, "last_trade_date": rows[-1].trade_date,
                      "data_source": source, "synthetic": source in synthetic_sources, **item})
    # 값이 없는 종목은 정렬 방향과 관계없이 뒤로 보낸다
    ranked = sorted((i for i in found if i[sort] is not None), key=lambda i: i["instrument_id"])
    ranked.sort(key=lambda i: i[sort], reverse=descending)
    ranked += [i for i in found if i[sort] is None]
    return {"as_of": now, "currency": criteria.currency, "min_avg_value": criteria.min_avg_value, "evaluated": evaluated,
            "matched": len(found), "excluded": dict(excluded), "items": ranked[:limit]}
