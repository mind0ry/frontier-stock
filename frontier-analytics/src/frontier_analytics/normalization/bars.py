"""일봉 정규화 계약: 모든 공급자(실시간·과거·replay·fixture)는 원시 데이터를 DailyBar로 변환해 넘긴다.

규칙: 가격은 Decimal(float 금지), 시각은 UTC aware datetime, 출처·관측 시각·이용 가능 시각을 반드시 채운다.
available_at = 이 값을 실제로 알 수 있었던 가장 이른 시각(장 마감 + 공급 지연). REPLAY 미래 정보 차단의 기준이다.
"""

from dataclasses import dataclass
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation


class NormalizationError(ValueError):
    pass


@dataclass(frozen=True)
class DailyBar:
    instrument_id: str
    trade_date: date
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: int
    currency: str
    # 수정주가 여부 (액면분할·배당 반영). 원본 가격과 섞지 않는다.
    adjusted: bool
    source: str
    available_at: datetime
    observed_at: datetime


def to_decimal(value: object, field: str) -> Decimal:
    if isinstance(value, float):
        # float는 문자열을 거쳐 변환해 이진 오차가 그대로 들어오지 않게 한다.
        value = repr(value)
    try:
        result = Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise NormalizationError(f"{field}: invalid decimal {value!r}") from exc
    if not result.is_finite():
        raise NormalizationError(f"{field}: non-finite {value!r}")
    return result


def to_utc(value: datetime, field: str) -> datetime:
    if value.tzinfo is None:
        raise NormalizationError(f"{field}: naive datetime is not allowed")
    return value.astimezone(timezone.utc)


def normalize_daily_bar(
    *,
    instrument_id: str,
    trade_date: date,
    open: object,
    high: object,
    low: object,
    close: object,
    volume: object,
    currency: str,
    adjusted: bool,
    source: str,
    available_at: datetime,
    observed_at: datetime,
) -> DailyBar:
    try:
        volume_int = int(volume)
    except (TypeError, ValueError) as exc:
        raise NormalizationError(f"volume: invalid integer {volume!r}") from exc
    return DailyBar(
        instrument_id=instrument_id,
        trade_date=trade_date,
        open=to_decimal(open, "open"),
        high=to_decimal(high, "high"),
        low=to_decimal(low, "low"),
        close=to_decimal(close, "close"),
        volume=volume_int,
        currency=currency,
        adjusted=adjusted,
        source=source,
        available_at=to_utc(available_at, "available_at"),
        observed_at=to_utc(observed_at, "observed_at"),
    )
