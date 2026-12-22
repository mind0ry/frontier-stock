"""시장 이벤트 감지 (순수 함수): 일봉 시계열에서 가격 급변(price_jump)·거래량 급증(volume_spike)을 찾는다.

임계값은 초기 가정이며 과거 데이터 검증 후 조정한다(MASTER_PROMPT §5). 이벤트 시각은 일봉의 available_at을 따른다.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal

from frontier_analytics.indicators.daily import pct_change, prior_mean


@dataclass(frozen=True)
class BarPoint:
    """감지에 필요한 일봉 최소 정보 (DB 행·DailyBar 어느 쪽에서도 만들 수 있다)."""

    instrument_id: str
    trade_date: date
    close: Decimal
    volume: int
    available_at: datetime
    source: str


@dataclass(frozen=True)
class Thresholds:
    # 전일 대비 종가 변화율 절댓값
    price_jump: Decimal = Decimal("0.08")
    # 이전 N일 평균 대비 거래량 배수
    volume_multiple: Decimal = Decimal("3")
    volume_window: int = 20


@dataclass(frozen=True)
class DetectedEvent:
    type: str
    instrument_id: str
    trade_date: date
    occurred_at: datetime
    available_at: datetime
    data_source: str
    payload: dict = field(default_factory=dict)
    # 같은 날 같은 종목에 여러 건이 있을 수 있는 유형(뉴스·공시)을 구분하는 값
    dedupe_key: str = ""


def _fmt(value: Decimal) -> str:
    return format(value.quantize(Decimal("0.0001")).normalize(), "f")


def detect(points: Sequence[BarPoint], thresholds: Thresholds = Thresholds()) -> list[DetectedEvent]:
    """같은 종목·출처의 일봉(날짜순)에서 이벤트 목록을 만든다."""
    points = sorted(points, key=lambda p: p.trade_date)
    returns = pct_change([p.close for p in points])
    avg_volume = prior_mean([p.volume for p in points], thresholds.volume_window)
    events: list[DetectedEvent] = []
    for point, ret, avg in zip(points, returns, avg_volume):
        if ret is not None and abs(ret) >= thresholds.price_jump:
            events.append(
                DetectedEvent(
                    type="price_jump",
                    instrument_id=point.instrument_id,
                    trade_date=point.trade_date,
                    occurred_at=point.available_at,
                    available_at=point.available_at,
                    data_source=point.source,
                    payload={"return": _fmt(ret), "close": format(point.close.normalize(), "f"),
                             "threshold": _fmt(thresholds.price_jump)},
                )
            )
        if avg is not None and avg > 0 and Decimal(point.volume) >= avg * thresholds.volume_multiple:
            events.append(
                DetectedEvent(
                    type="volume_spike",
                    instrument_id=point.instrument_id,
                    trade_date=point.trade_date,
                    occurred_at=point.available_at,
                    available_at=point.available_at,
                    data_source=point.source,
                    payload={"volume": str(point.volume), "avg_volume": _fmt(avg),
                             "multiple": _fmt(Decimal(point.volume) / avg), "window": str(thresholds.volume_window)},
                )
            )
    return events
