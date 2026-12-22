"""합성 데이터 공급자(fixture): 네트워크 없이 종목별 시드로 결정론적인 가짜 일봉을 만든다. 개발·테스트·파이프라인 검증 전용.

종목 식별 정보(코드·이름)는 실제 종목이지만 가격·거래량은 전부 가짜다. source="fixture-synthetic"으로 구분된다.
주말만 휴장으로 처리하며 실제 거래소 휴일은 반영하지 않는다. 약 1% 확률의 충격일(±10%, 거래량 4배)이 포함된다.
"""

import hashlib
import random
from collections.abc import Sequence
from datetime import date, datetime, time, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal
from zoneinfo import ZoneInfo

from frontier_analytics.instruments.schemas import EXCHANGE_CURRENCY, InstrumentUpsert
from frontier_analytics.normalization.bars import DailyBar, normalize_daily_bar
from frontier_analytics.providers.base import ProviderError, ProviderInfo

SOURCE = "fixture-synthetic"

INFO = ProviderInfo(
    name="fixture",
    description="결정론적 합성 일봉 (가짜 가격). 파이프라인 개발·테스트 전용",
    markets=("KR", "US"),
    datasets=("instruments", "daily_bars"),
    synthetic=True,
    requires_api_key=False,
    delay="없음 (합성)",
    rate_limit="없음",
    storage_allowed="해당 없음 (자체 생성 데이터)",
    automated_trading_allowed="금지 (가짜 데이터)",
    verified=True,
)

_INSTRUMENTS = (
    ("XKRX", "005930", "삼성전자", Decimal("70000")),
    ("XKRX", "000660", "SK하이닉스", Decimal("180000")),
    ("XKOS", "247540", "에코프로비엠", Decimal("200000")),
    ("XNAS", "AAPL", "Apple Inc.", Decimal("190")),
    ("XNAS", "NVDA", "NVIDIA Corporation", Decimal("120")),
)
_CLOSE_TIME = {"KRW": (ZoneInfo("Asia/Seoul"), time(15, 30)), "USD": (ZoneInfo("America/New_York"), time(16, 0))}
# 합성 데이터의 공급 지연 (장 마감 후 이 시간이 지나야 알 수 있다고 가정)
_AVAILABLE_DELAY = timedelta(minutes=30)


class FixtureProvider:
    info = INFO

    def __init__(self, observed_at: datetime | None = None):
        self._observed_at = observed_at

    def list_instruments(self) -> Sequence[InstrumentUpsert]:
        return [
            InstrumentUpsert(exchange=ex, symbol=sym, name=name, source=SOURCE, external_ids={"fixture": sym})
            for ex, sym, name, _ in _INSTRUMENTS
        ]

    def fetch_daily_bars(self, instrument_id: str, start: date, end: date) -> Sequence[DailyBar]:
        spec = next((i for i in _INSTRUMENTS if f"{i[0]}:{i[1]}" == instrument_id), None)
        if spec is None:
            raise ProviderError(f"fixture has no instrument {instrument_id}")
        if end < start:
            raise ProviderError("end must not be before start")
        exchange, _, _, base_price = spec
        currency = EXCHANGE_CURRENCY[exchange]
        tz, close_time = _CLOSE_TIME[currency]
        tick = Decimal("1") if currency == "KRW" else Decimal("0.01")
        now = datetime.now(timezone.utc)

        # 시작일과 무관하게 같은 날짜에는 같은 가격이 나오도록 고정 기준일부터 순서대로 생성한다.
        rng = random.Random(int.from_bytes(hashlib.sha256(instrument_id.encode()).digest()[:8], "big"))
        day = date(2020, 1, 1)
        price = base_price
        bars: list[DailyBar] = []
        while day <= end:
            if day.weekday() < 5:
                change = Decimal(str(round(rng.gauss(0, 0.02), 6)))
                # 약 1% 확률로 충격일(±10% 가격, 거래량 4배)을 넣어 이벤트 감지 경로를 검증할 수 있게 한다.
                shock = rng.random() < 0.01
                if shock:
                    change = Decimal("0.1") if rng.random() < 0.5 else Decimal("-0.1")
                open_ = price
                close = max(tick, (price * (1 + change)).quantize(tick, ROUND_HALF_UP))
                spread = Decimal(str(round(abs(rng.gauss(0, 0.01)), 6)))
                high = (max(open_, close) * (1 + spread)).quantize(tick, ROUND_HALF_UP)
                low = max(tick, (min(open_, close) * (1 - spread)).quantize(tick, ROUND_HALF_UP))
                volume = int(rng.uniform(100_000, 5_000_000)) * (4 if shock else 1)
                price = close
                if day >= start:
                    available_at = datetime.combine(day, close_time, tz) + _AVAILABLE_DELAY
                    if available_at <= now:
                        bars.append(
                            normalize_daily_bar(
                                instrument_id=instrument_id,
                                trade_date=day,
                                open=open_,
                                high=high,
                                low=low,
                                close=close,
                                volume=volume,
                                currency=currency,
                                adjusted=False,
                                source=SOURCE,
                                available_at=available_at,
                                observed_at=self._observed_at or now,
                            )
                        )
            day += timedelta(days=1)
        return bars
