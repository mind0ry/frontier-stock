"""한국투자증권 Open API 공급자: 국내·미국 종목 마스터(공개 파일)와 일봉(원주가), 국내 당일 1분봉. 시세 조회만 하며 주문 기능은 없다.

공식 예제 저장소(koreainvestment/open-trading-api)의 규격을 따른다. 접근 토큰은 약 24시간 유효하고 발급 횟수 제한이 있어
프로세스 메모리에 보관해 재사용한다(디스크·DB·로그에는 남기지 않는다).
"""

import io
import threading
import time
import zipfile
from collections.abc import Callable, Iterator, Sequence
from datetime import date, datetime, timedelta, timezone
from datetime import time as clock
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

import httpx

from frontier_analytics.instruments.schemas import InstrumentUpsert
from frontier_analytics.normalization.bars import DailyBar, NormalizationError, normalize_daily_bar, to_decimal
from frontier_analytics.providers.base import ProviderError, ProviderInfo
from frontier_analytics.providers.http import RateLimiter, json_object, request
from frontier_analytics.storage.minute_bars import MinuteBar

SOURCE = "kis"
KST = ZoneInfo("Asia/Seoul")
BASE_URLS = {
    "real": "https://openapi.koreainvestment.com:9443",
    "paper": "https://openapivts.koreainvestment.com:29443",
}
# 호출 간격(초). 공식 한도를 확인하지 못해 알려진 값보다 보수적으로 잡았다.
INTERVALS = {"real": 0.1, "paper": 1.1}
MASTER_URL = "https://new.real.download.dws.co.kr/common/master/{}"
# (파일 이름, 거래소, 행 끝 고정 길이 영역의 글자 수 — 줄바꿈 제외)
MASTER_FILES = (("kospi", "XKRX", 227), ("kosdaq", "XKOS", 221))
# 미국 종목 마스터: 파일 이름 → (주식 거래소, ETF 거래소). KIS의 '아멕스'에는 NYSE American과 NYSE Arca 등이 섞여 있어
# 주식은 XASE, ETF는 ARCX로 적는다(ETF 일부는 실제 상장지가 다를 수 있다). 시세 조회에는 둘 다 AMS를 쓴다.
US_MASTER_FILES = {"nas": ("XNAS", "XNAS"), "nys": ("XNYS", "XNYS"), "ams": ("XASE", "ARCX")}
US_CODES = {"XNAS": "NAS", "XNYS": "NYS", "XASE": "AMS", "ARCX": "AMS"}
US_TZ = ZoneInfo("America/New_York")
# 미국 정규장 마감(16:00) 뒤 여유
US_BAR_READY = clock(17, 0)
# 종목 그룹 코드 → 자산 유형. 그 밖의 그룹(수익증권·인프라펀드 등)은 다루지 않는다.
ASSET_TYPES = {"ST": "stock", "DR": "stock", "FS": "stock", "EF": "etf", "EN": "etn", "RT": "reit"}
# 한 번에 최대 100건이므로 거래일 100일을 넘지 않는 달력 일수로 나눈다
WINDOW_DAYS = 130
# 장 마감 후 이 시각이 지나야 그날 일봉을 확정된 것으로 본다 (시간외 단일가 종료 18:00 이후)
BAR_READY = clock(18, 10)
# 당일 분봉은 한 번에 30개씩, 정규장(09:00~15:30) 것만 받는다
MINUTE_PAGE = 30
SESSION_OPEN, SESSION_CLOSE = clock(9, 0), clock(15, 30)
_TOKEN_EXPIRED = {"EGW00121", "EGW00123"}
_RATE_LIMITED = "EGW00201"

INFO = ProviderInfo(
    name="kis",
    description="한국투자증권 Open API (국내·미국 종목, 일봉)",
    markets=("KR", "US"),
    datasets=("instruments", "daily_bars", "minute_bars"),
    synthetic=False,
    requires_api_key=True,
    delay="당일 일봉은 국내 18:10(한국 시간), 미국 17:00(동부 시간) 이후 수집",
    rate_limit="공식 수치 미확인. 모의 1.1초, 실전 0.1초 간격으로 호출",
    storage_allowed="미확인",
    automated_trading_allowed="미확인 (이 어댑터는 조회만 한다)",
    verified=False,
    notes="KIS_APP_KEY, KIS_APP_SECRET 필요. 저장·재배포 조건은 약관 확인 필요",
    source=SOURCE,
)


class TokenCache:
    """프로세스 안에서 공유하는 접근 토큰 (앱키·서버별)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._tokens: dict[tuple[str, str], tuple[str, datetime]] = {}

    def get(self, key: tuple[str, str], issue: Callable[[], tuple[str, datetime]]) -> str:
        with self._lock:
            token, expires = self._tokens.get(key, ("", datetime(2000, 1, 1, tzinfo=timezone.utc)))
            if expires - timedelta(minutes=10) <= datetime.now(timezone.utc):
                token, expires = issue()
                self._tokens[key] = (token, expires)
            return token

    def drop(self, key: tuple[str, str]) -> None:
        with self._lock:
            self._tokens.pop(key, None)


_TOKENS = TokenCache()
_LIMITERS = {env: RateLimiter(seconds) for env, seconds in INTERVALS.items()}


def _unzip(data: bytes) -> list[str]:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            return archive.read(archive.namelist()[0]).decode("cp949").splitlines()
    except (zipfile.BadZipFile, IndexError, UnicodeDecodeError) as exc:
        raise ProviderError(f"kis: invalid master file ({type(exc).__name__})") from None


def parse_us_master(data: bytes, stock_exchange: str, etf_exchange: str) -> list[InstrumentUpsert]:
    """미국 종목 마스터(탭 구분 24열). 5열 코드, 7열 한글명, 8열 영문명, 9열 유형(2 주식, 3 ETP), 23열 002면 ETN."""
    result = []
    for row in (line.split("\t") for line in _unzip(data)):
        if len(row) != 24 or row[8] not in ("2", "3") or not row[4].strip():
            continue
        symbol, name = row[4].strip().replace("/", "."), row[6].strip() or row[7].strip()
        kind = "stock" if row[8] == "2" else "etn" if row[22] == "002" else "etf"
        if name and len(symbol) <= 20 and symbol.replace(".", "").replace("-", "").isalnum():
            result.append(InstrumentUpsert(
                exchange=stock_exchange if kind == "stock" else etf_exchange, symbol=symbol, name=name, asset_type=kind,
                source=SOURCE, external_ids={"kis": row[4].strip(), "name_en": row[7].strip()}))
    if not result:
        raise ProviderError("kis: US master file has no instruments (format changed?)")
    return result


def parse_master(data: bytes, exchange: str, tail: int) -> list[InstrumentUpsert]:
    """종목 마스터 ZIP(cp949 고정 길이) → 종목 목록. 앞: 단축코드 9, 표준코드 12, 이름 / 뒤 tail자: 그룹 코드 2자로 시작."""
    result = []
    for row in _unzip(data):
        if len(row) <= tail + 21:
            continue
        symbol, isin, name, group = row[:9].strip(), row[9:21].strip(), row[21:-tail].strip(), row[-tail:][:2]
        if group in ASSET_TYPES and symbol and name:
            result.append(InstrumentUpsert(exchange=exchange, symbol=symbol, name=name, asset_type=ASSET_TYPES[group],
                                           source=SOURCE, external_ids={"kis": symbol, "isin": isin}))
    if not result:
        raise ProviderError("kis: master file has no instruments (format changed?)")
    return result


def windows(start: date, end: date) -> Iterator[tuple[date, date]]:
    while start <= end:
        stop = min(end, start + timedelta(days=WINDOW_DAYS - 1))
        yield start, stop
        start = stop + timedelta(days=1)


_US_FIELDS = {"stck_oprc": "open", "stck_hgpr": "high", "stck_lwpr": "low", "stck_clpr": "clos", "acml_vol": "tvol"}


def _day(value: str) -> date:
    try:
        return datetime.strptime(value, "%Y%m%d").date()
    except (TypeError, ValueError) as exc:
        raise ProviderError(f"kis: unexpected daily bar row ({type(exc).__name__})") from None


class KisProvider:
    info = INFO

    def __init__(
        self, app_key: str, app_secret: str, env: str = "paper", transport: httpx.BaseTransport | None = None,
        tokens: TokenCache | None = None, limiter: RateLimiter | None = None,
        sleep: Callable[[float], None] = time.sleep, now: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
    ):
        self._key, self._secret, self._env = app_key, app_secret, env
        self._client = httpx.Client(timeout=15, transport=transport)
        self._tokens, self._limiter = tokens or _TOKENS, limiter or _LIMITERS[env]
        self._sleep, self._now = sleep, now

    def _request(self, method: str, url: str, **kwargs: Any) -> httpx.Response:
        return request(self._client, "kis", self._limiter, method, url, sleep=self._sleep, **kwargs)

    def _issue_token(self) -> tuple[str, datetime]:
        data = json_object(self._request("POST", f"{BASE_URLS[self._env]}/oauth2/tokenP", json={
            "grant_type": "client_credentials", "appkey": self._key, "appsecret": self._secret}), "kis")
        try:
            expires = datetime.strptime(data["access_token_token_expired"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=KST)
            return data["access_token"], expires
        except (KeyError, TypeError, ValueError):
            code = data.get("error_code", "unknown")
            raise ProviderError(f"kis: token issue failed ({code}); check app key, secret and KIS_ENV") from None

    def _get(self, path: str, tr_id: str, params: dict[str, str]) -> dict[str, Any]:
        token_key = (self._env, self._key)
        code = ""
        for attempt in range(3):
            token = self._tokens.get(token_key, self._issue_token)
            data = json_object(self._request("GET", BASE_URLS[self._env] + path, params=params, headers={
                "authorization": f"Bearer {token}", "appkey": self._key, "appsecret": self._secret,
                "tr_id": tr_id, "custtype": "P"}), "kis")
            if data.get("rt_cd") == "0":
                return data
            code = str(data.get("msg_cd", "unknown"))
            if code in _TOKEN_EXPIRED:
                self._tokens.drop(token_key)
            elif code == _RATE_LIMITED:
                self._sleep(1.0 + attempt)
            else:
                break
        raise ProviderError(f"kis: {tr_id} failed ({code})")

    def list_instruments(self) -> Sequence[InstrumentUpsert]:
        result: list[InstrumentUpsert] = []
        for name, exchange, tail in MASTER_FILES:
            result += parse_master(self._download(MASTER_URL.format(f"{name}_code"), "mst"), exchange, tail)
        for name, exchanges in US_MASTER_FILES.items():
            result += parse_us_master(self._download(MASTER_URL.format(f"{name}mst"), "cod"), *exchanges)
        return result

    def _download(self, url: str, extension: str) -> bytes:
        response = self._request("GET", f"{url}.{extension}.zip")
        if response.status_code != 200:
            raise ProviderError(f"kis: master file HTTP {response.status_code}")
        return response.content

    def _daily_rows(self, instrument_id: str, start: date, end: date, adjusted: bool) -> Iterator[tuple[date, dict]]:
        """기간 안의 (거래일, 응답 행). 날짜순이 아니다. 미국 응답은 국내와 같은 항목 이름으로 바꿔 준다."""
        exchange, _, symbol = instrument_id.partition(":")
        if exchange not in ("XKRX", "XKOS", *US_CODES):
            raise ProviderError(f"kis: {exchange} is not supported")
        if end < start:
            raise ProviderError("end must not be before start")
        for first, last in windows(start, end):
            if exchange in US_CODES:
                data = self._get("/uapi/overseas-price/v1/quotations/dailyprice", "HHDFS76240000", {
                    "AUTH": "", "EXCD": US_CODES[exchange], "SYMB": symbol.replace(".", "/"), "GUBN": "0",
                    "BYMD": f"{last:%Y%m%d}", "MODP": "1" if adjusted else "0"})
                for row in data.get("output2") or []:
                    if row and row.get("xymd") and first <= _day(row["xymd"]) <= last:
                        yield _day(row["xymd"]), {k: row.get(v) for k, v in _US_FIELDS.items()}
                continue
            data = self._get(
                "/uapi/domestic-stock/v1/quotations/inquire-daily-itemchartprice", "FHKST03010100",
                {"FID_COND_MRKT_DIV_CODE": "J", "FID_INPUT_ISCD": symbol, "FID_INPUT_DATE_1": f"{first:%Y%m%d}",
                 "FID_INPUT_DATE_2": f"{last:%Y%m%d}", "FID_PERIOD_DIV_CODE": "D", "FID_ORG_ADJ_PRC": "0" if adjusted else "1"},
            )
            for row in data.get("output2") or []:
                if not row or not row.get("stck_bsop_date"):
                    continue
                day = _day(row["stck_bsop_date"])
                if start <= day <= end:
                    yield day, row

    def fetch_daily_bars(self, instrument_id: str, start: date, end: date) -> Sequence[DailyBar]:
        us = instrument_id.partition(":")[0] in US_CODES
        now = self._now()
        bars: dict[date, DailyBar] = {}
        for day, row in self._daily_rows(instrument_id, start, end, adjusted=False):
            available_at = datetime.combine(day, US_BAR_READY, US_TZ) if us else datetime.combine(day, BAR_READY, KST)
            if available_at > now:
                continue  # 장중의 미확정 일봉은 저장하지 않는다
            try:
                bars[day] = normalize_daily_bar(
                    instrument_id=instrument_id, trade_date=day, open=row["stck_oprc"], high=row["stck_hgpr"],
                    low=row["stck_lwpr"], close=row["stck_clpr"], volume=row["acml_vol"], currency="USD" if us else "KRW",
                    adjusted=False, source=SOURCE, available_at=available_at, observed_at=now)
            except (KeyError, NormalizationError) as exc:
                raise ProviderError(f"kis: unexpected daily bar row ({type(exc).__name__})") from None
        return [bars[day] for day in sorted(bars)]

    def fetch_minute_bars(self, instrument_id: str, day: date, since: datetime | None = None) -> Sequence[MinuteBar]:
        """국내 종목의 오늘 1분봉(끝난 분만). since보다 뒤의 것만 받는다.

        KIS는 지난 날의 분봉을 주지 않으므로 day가 오늘이 아니면 빈 목록이다.

        응답의 체결 시각을 그 1분의 시작으로 본다. 실제 계좌로 확인하기 전의 가정이다(docs/PROGRESS.md 테스트 대기 목록).
        """
        exchange, _, symbol = instrument_id.partition(":")
        if exchange not in ("XKRX", "XKOS"):
            raise ProviderError(f"kis: minute bars are not supported for {exchange}")
        now = self._now().astimezone(KST)
        if day != now.date() or now.time() < SESSION_OPEN:
            return []
        opened = datetime.combine(day, SESSION_OPEN, KST)
        cursor = min(now, datetime.combine(day, SESSION_CLOSE, KST))
        bars: dict[datetime, MinuteBar] = {}
        while cursor >= opened and (since is None or cursor > since):
            data = self._get("/uapi/domestic-stock/v1/quotations/inquire-time-itemchartprice", "FHKST03010200", {
                "FID_COND_MRKT_DIV_CODE": "J", "FID_INPUT_ISCD": symbol, "FID_INPUT_HOUR_1": f"{cursor:%H%M%S}",
                "FID_PW_DATA_INCU_YN": "N", "FID_ETC_CLS_CODE": ""})
            rows = [row for row in data.get("output2") or [] if row and row.get("stck_cntg_hour")]
            oldest = cursor
            for row in rows:
                try:
                    at = datetime.combine(day, datetime.strptime(row["stck_cntg_hour"], "%H%M%S").time(), KST).replace(second=0)
                    oldest = min(oldest, at)
                    # 아직 끝나지 않은 1분과 이미 받은 것은 버린다
                    if at < opened or at + timedelta(minutes=1) > now or (since is not None and at <= since):
                        continue
                    bars[at] = MinuteBar(instrument_id, at, to_decimal(row["stck_oprc"], "open"), to_decimal(row["stck_hgpr"], "high"),
                                         to_decimal(row["stck_lwpr"], "low"), to_decimal(row["stck_prpr"], "close"),
                                         int(row["cntg_vol"]), SOURCE)
                except (KeyError, ValueError, NormalizationError) as exc:
                    raise ProviderError(f"kis: unexpected minute bar row ({type(exc).__name__})") from None
            if len(rows) < MINUTE_PAGE or oldest >= cursor or oldest <= opened:
                break
            # 한 분을 겹쳐 받아 쪽 사이에 빠지는 분이 없게 한다
            cursor = oldest
        return [bars[at] for at in sorted(bars)]

    def fetch_adjusted_closes(self, instrument_id: str, start: date, end: date) -> dict[date, Decimal]:
        """수정주가 종가. 저장하지 않고 원주가와 비교해 분할 등 조정 비율을 찾는 데만 쓴다."""
        try:
            return {day: to_decimal(row["stck_clpr"], "close")
                    for day, row in self._daily_rows(instrument_id, start, end, adjusted=True)}
        except (KeyError, NormalizationError) as exc:
            raise ProviderError(f"kis: unexpected daily bar row ({type(exc).__name__})") from None
