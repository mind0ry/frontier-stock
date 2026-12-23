"""시장 ETF 일봉으로 국내·미국 시장 상태를 조회한다. as_of 시각까지 알 수 있었던 일봉만 쓴다."""

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from frontier_analytics.market_regime.rules import LOOKBACK_BARS, classify
from frontier_analytics.paper_trading.snapshots import MARKET_BENCHMARKS
from frontier_analytics.storage.adjustments import adjusted_bars
from frontier_analytics.storage.market_data import DEFAULT_PRICE_SOURCE, DailyBarRecord


def current(session: Session, as_of: datetime | None, synthetic_sources: tuple[str, ...], include_synthetic: bool) -> list[dict[str, Any]]:
    """시장마다 한 건. 일봉이 부족하면 state가 None이다."""
    as_of = as_of or datetime.now(timezone.utc)
    result = []
    for currency, instrument_id in MARKET_BENCHMARKS.items():
        query = (
            select(DailyBarRecord)
            .where(DailyBarRecord.instrument_id == instrument_id, DailyBarRecord.adjusted.is_(False),
                   DailyBarRecord.available_at <= as_of, DEFAULT_PRICE_SOURCE)
            .order_by(DailyBarRecord.trade_date.desc())
            .limit(LOOKBACK_BARS)
        )
        if not include_synthetic:
            query = query.where(DailyBarRecord.source.not_in(synthetic_sources))
        rows = list(reversed(session.scalars(query).all()))
        rows = [r for r in rows if r.source == rows[-1].source]
        regimes = classify([r.close for r in adjusted_bars(session, rows)])
        last = regimes[-1] if regimes else None
        since = None
        if last is not None:
            # 지금 상태가 이어지기 시작한 날 (조회한 범위 안에서)
            for row, regime in zip(reversed(rows), reversed(regimes)):
                if regime is None or regime.state != last.state:
                    break
                since = row.trade_date
        result.append({
            "currency": currency, "instrument_id": instrument_id, "as_of": as_of, "bars_used": len(rows),
            "last_trade_date": rows[-1].trade_date if rows else None,
            "staleness_days": (as_of.date() - rows[-1].trade_date).days if rows else None,
            "data_source": rows[-1].source if rows else None, "synthetic": bool(rows) and rows[-1].source in synthetic_sources,
            "state": last.state if last else None, "since": since, "trend": last.trend if last else None,
            "high_volatility": last.high_volatility if last else None,
            "close_vs_sma_60": round(last.close_vs_long, 6) if last else None,
            "volatility_20d_annualized": round(last.volatility, 6) if last else None,
            "volatility_percentile": last.volatility_percentile if last else None,
        })
    return result
