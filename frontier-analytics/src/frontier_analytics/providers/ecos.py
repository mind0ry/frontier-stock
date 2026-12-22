"""한국은행 ECOS 경제지표 공급자: 기준금리, 국고채 3년, 원/달러 환율, 소비자물가지수.

규격: https://ecos.bok.or.kr/api/ (통계조회 StatisticSearch). 인증키가 주소 경로에 들어가므로 오류에 주소를 남기지 않는다.
발표 시각은 제공되지 않아 일별 값은 그날이 끝난 시각, 월별 값은 그달이 끝나고 10일 뒤를 '알 수 있었던 시각'으로 본다.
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

SOURCE = "ecos"
KST = ZoneInfo("Asia/Seoul")
URL = "https://ecos.bok.or.kr/api/StatisticSearch/{key}/json/kr/1/{rows}/{table}/{cycle}/{start}/{end}/{item}"
# 지표 → (통계표, 주기, 항목)
TABLES = {
    "KR_BASE_RATE": ("722Y001", "D", "0101000"),
    "KR_GOV_3Y": ("817Y002", "D", "010200000"),
    "USD_KRW": ("731Y001", "D", "0000001"),
    "KR_CPI": ("901Y009", "M", "0"),
}
MONTHLY_DELAY = timedelta(days=10)
MAX_ROWS = 10_000
_LIMITER = RateLimiter(0.3)

INFO = ProviderInfo(
    name="ecos",
    description="한국은행 ECOS 경제지표 (금리·환율·물가)",
    markets=("KR",),
    datasets=("macro",),
    synthetic=False,
    requires_api_key=True,
    delay="지표별 발표 일정에 따름",
    rate_limit="미확인. 0.3초 간격으로 호출",
    storage_allowed="미확인",
    automated_trading_allowed="미확인",
    verified=False,
    notes="ECOS_API_KEY 필요 (무료)",
    source=SOURCE,
)


class EcosProvider:
    info = INFO

    def __init__(
        self, api_key: str, transport: httpx.BaseTransport | None = None, limiter: RateLimiter | None = None,
        sleep: Callable[[float], None] = time.sleep, now: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
        max_rows: int = MAX_ROWS,
    ):
        self._key, self._limiter, self._sleep, self._now, self._rows = api_key, limiter or _LIMITER, sleep, now, max_rows
        self._client = httpx.Client(timeout=20, transport=transport)

    def fetch_macro(self, start: date, end: date) -> Sequence[MacroPoint]:
        return [p for series_id in TABLES for p in self._series(series_id, start, end)]

    def _series(self, series_id: str, start: date, end: date) -> list[MacroPoint]:
        table, cycle, item = TABLES[series_id]
        style = "%Y%m%d" if cycle == "D" else "%Y%m"
        url = URL.format(key=self._key, rows=self._rows, table=table, cycle=cycle, start=start.strftime(style),
                         end=end.strftime(style), item=item)
        data = json_object(request(self._client, "ecos", self._limiter, "GET", url, sleep=self._sleep), "ecos")
        if "StatisticSearch" not in data:
            code = (data.get("RESULT") or {}).get("CODE", "unknown")
            if code == "INFO-200":  # 해당 기간 자료 없음
                return []
            raise ProviderError(f"ecos: {series_id} failed ({code})")
        now, points = self._now(), []
        try:
            body = data["StatisticSearch"]
            if int(body["list_total_count"]) > len(body["row"]):
                raise ProviderError(f"ecos: {series_id} has more rows than requested")
            for row in body["row"]:
                if row["DATA_VALUE"] in (None, "", "-"):
                    continue
                day = datetime.strptime(row["TIME"], style).date()
                if cycle == "D":
                    ready = datetime(day.year, day.month, day.day, tzinfo=KST) + timedelta(days=1)
                else:
                    following = (day.replace(day=28) + timedelta(days=4)).replace(day=1)
                    ready = datetime(following.year, following.month, 1, tzinfo=KST) + MONTHLY_DELAY
                points.append(MacroPoint(series_id, day, Decimal(row["DATA_VALUE"]), SOURCE, min(now, ready)))
        except (KeyError, TypeError, ValueError, InvalidOperation) as exc:
            raise ProviderError(f"ecos: unexpected row ({type(exc).__name__})") from None
        return points
