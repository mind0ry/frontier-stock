"""미국 FRED 경제지표 공급자: 기준금리 상단, 국채 10년, 소비자물가지수, 실업률.

규격: https://fred.stlouisfed.org/docs/api/fred/series_observations.html . 처음 발표된 값(output_type=4)만 받아 나중에 고친 값이
과거에 섞이지 않게 하고, 각 값의 realtime_start(처음 실린 날)가 끝난 시각을 '알 수 있었던 시각'으로 본다.
"""

import time
from collections.abc import Callable, Sequence
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from zoneinfo import ZoneInfo

import httpx

from frontier_analytics.macro.models import MacroPoint
from frontier_analytics.providers.base import ProviderError, ProviderInfo
from frontier_analytics.providers.http import RateLimiter, json_object, request

SOURCE = "fred"
US_TZ = ZoneInfo("America/New_York")
URL = "https://api.stlouisfed.org/fred/series/observations"
SERIES_IDS = {"US_FED_RATE": "DFEDTARU", "US_GOV_10Y": "DGS10", "US_CPI": "CPIAUCNS", "US_UNEMPLOYMENT": "UNRATE"}
_LIMITER = RateLimiter(0.6)

INFO = ProviderInfo(
    name="fred",
    description="FRED 미국 경제지표 (금리·물가·고용)",
    markets=("US",),
    datasets=("macro",),
    synthetic=False,
    requires_api_key=True,
    delay="지표별 발표 일정에 따름",
    rate_limit="미확인. 0.6초 간격으로 호출",
    storage_allowed="미확인",
    automated_trading_allowed="미확인",
    verified=False,
    notes="FRED_API_KEY 필요 (무료)",
    source=SOURCE,
)


class FredProvider:
    info = INFO

    def __init__(
        self, api_key: str, transport: httpx.BaseTransport | None = None, limiter: RateLimiter | None = None,
        sleep: Callable[[float], None] = time.sleep, now: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
    ):
        self._key, self._limiter, self._sleep, self._now = api_key, limiter or _LIMITER, sleep, now
        self._client = httpx.Client(timeout=20, transport=transport)

    def fetch_macro(self, start: date, end: date) -> Sequence[MacroPoint]:
        return [p for series_id, code in SERIES_IDS.items() for p in self._series(series_id, code, start)]

    def _series(self, series_id: str, code: str, start: date) -> list[MacroPoint]:
        first = start.replace(day=1).isoformat()
        response = request(self._client, "fred", self._limiter, "GET", URL, sleep=self._sleep, params={
            "series_id": code, "api_key": self._key, "file_type": "json", "observation_start": first,
            "realtime_start": first, "realtime_end": "9999-12-31", "output_type": "4"})
        if response.status_code != 200:
            raise ProviderError(f"fred: {series_id} HTTP {response.status_code}")
        now, points = self._now(), []
        try:
            for row in json_object(response, "fred")["observations"]:
                if row["value"] in (".", ""):  # 휴일 등 값 없음
                    continue
                released = date.fromisoformat(row["realtime_start"])
                ready = datetime(released.year, released.month, released.day, tzinfo=US_TZ) + timedelta(days=1)
                points.append(MacroPoint(series_id, date.fromisoformat(row["date"]), Decimal(row["value"]), SOURCE, min(now, ready)))
        except (KeyError, TypeError, ValueError, InvalidOperation) as exc:
            raise ProviderError(f"fred: unexpected observation ({type(exc).__name__})") from None
        return points
