"""시점 기준 Market Context 구성: as_of 시각까지 알 수 있었던 일봉·이벤트·재무 보고서만으로 종목 요약 지표를 만든다.

지표: 최근 종가, 1·5·20일 수익률, 20·60일 이동평균과 괴리, 20일 평균 거래량 대비 배수, 20일 변동성, 최근 이벤트, 데이터 신선도.
AI 직원이 근거로 쓰는 자료이므로 모든 값에 기준일·출처를 함께 넣는다. 데이터가 부족하면 해당 값은 None으로 둔다.
"""

import math
from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from frontier_analytics.events.models import MarketEvent
from frontier_analytics.fundamentals.service import list_financials
from frontier_analytics.fundamentals.valuation import build_valuation
from frontier_analytics.indicators.daily import pct_change, prior_mean, sma
from frontier_analytics.instruments.service import get_instrument
from frontier_analytics.storage.adjustments import apply, load
from frontier_analytics.storage.market_data import DEFAULT_PRICE_SOURCE, DailyBarRecord

LOOKBACK_BARS = 80


def _ret(closes: list[Decimal], days: int) -> Decimal | None:
    if len(closes) <= days or closes[-1 - days] <= 0:
        return None
    return closes[-1] / closes[-1 - days] - 1


def build_context(
    session: Session,
    instrument_id: str,
    as_of: datetime | None,
    synthetic_sources: tuple[str, ...],
    include_synthetic: bool = False,
    data_source: str | None = None,
) -> dict:
    """data_source를 주면 그 출처의 일봉만 쓴다 (연구용 CSV 재생처럼 출처를 고정한 경우)."""
    instrument = get_instrument(session, instrument_id)
    as_of = as_of or datetime.now(timezone.utc)
    query = (
        select(DailyBarRecord)
        .where(
            DailyBarRecord.instrument_id == instrument_id,
            DailyBarRecord.adjusted.is_(False),
            DailyBarRecord.available_at <= as_of,
            DailyBarRecord.source == data_source if data_source else DEFAULT_PRICE_SOURCE,
        )
        .order_by(DailyBarRecord.trade_date.desc())
        .limit(LOOKBACK_BARS)
    )
    if not include_synthetic:
        query = query.where(DailyBarRecord.source.not_in(synthetic_sources))
    rows = list(reversed(list(session.scalars(query))))
    # 출처가 섞이면 가장 최근 일봉의 출처만 사용한다.
    if rows:
        rows = [r for r in rows if r.source == rows[-1].source]

    context: dict = {
        "instrument_id": instrument_id,
        "name": instrument.name,
        "exchange": instrument.exchange,
        "currency": instrument.currency,
        "asset_type": instrument.asset_type,
        "as_of": as_of,
        "bars_used": len(rows),
        "data_source": rows[-1].source if rows else None,
        "synthetic": bool(rows) and rows[-1].source in synthetic_sources,
        "last_trade_date": rows[-1].trade_date if rows else None,
        "staleness_days": (as_of.date() - rows[-1].trade_date).days if rows else None,
        "indicators": {},
        "recent_events": [],
        "price_adjustments": [],
    }
    recent = list_financials(session, instrument_id, as_of, synthetic_sources, include_synthetic, limit=1)
    annual = list_financials(session, instrument_id, as_of, synthetic_sources, include_synthetic, limit=1, months=12)
    context["financials"] = recent + [a for a in annual if a not in recent]
    if rows:
        # 분할 등이 있었으면 이전 가격을 마지막 날 기준으로 맞춘다 (마지막 종가는 원주가 그대로)
        all_adjustments = load(session, instrument_id, rows[-1].source)
        if instrument.asset_type == "stock":
            context["valuation"] = build_valuation(session, rows[-1], as_of, synthetic_sources, all_adjustments)
        adjustments = [a for a in all_adjustments if rows[0].trade_date < a.ex_date <= rows[-1].trade_date]
        context["price_adjustments"] = [{"ex_date": a.ex_date, "ratio": a.ratio} for a in adjustments]
        rows = apply(rows, adjustments)
        closes = [r.close for r in rows]
        volumes = [r.volume for r in rows]
        sma20, sma60 = sma(closes, 20)[-1] if len(closes) >= 20 else None, sma(closes, 60)[-1] if len(closes) >= 60 else None
        avg_vol = prior_mean(volumes, 20)[-1] if len(volumes) > 20 else None
        daily = [r for r in pct_change(closes[-21:]) if r is not None]
        vol20 = None
        if len(daily) >= 2:
            mean = sum(daily) / len(daily)
            vol20 = Decimal(str(math.sqrt(float(sum((r - mean) ** 2 for r in daily) / (len(daily) - 1)) * 252)))
        context["indicators"] = {
            "close": closes[-1],
            "return_1d": _ret(closes, 1),
            "return_5d": _ret(closes, 5),
            "return_20d": _ret(closes, 20),
            "sma_20": sma20,
            "sma_60": sma60,
            "close_vs_sma_20": (closes[-1] / sma20 - 1) if sma20 else None,
            "close_vs_sma_60": (closes[-1] / sma60 - 1) if sma60 else None,
            "volume": volumes[-1],
            "avg_volume_20": avg_vol,
            "volume_vs_avg_20": (Decimal(volumes[-1]) / avg_vol) if avg_vol else None,
            "volatility_20d_annualized": vol20,
        }
        events = session.scalars(
            select(MarketEvent)
            .where(MarketEvent.instrument_id == instrument_id, MarketEvent.available_at <= as_of,
                   MarketEvent.data_source == rows[-1].source)
            .order_by(MarketEvent.trade_date.desc())
            .limit(10)
        )
        context["recent_events"] = [
            {"type": e.type, "trade_date": e.trade_date, "payload": e.payload} for e in events
        ]
    return context
