"""금융위원회 공공데이터(data.go.kr) 공급자: 날짜 하나로 국내 전 종목(유가증권·코스닥)과 ETF의 원주가 일봉을 받는다.

규격: https://www.data.go.kr/data/15094808/openapi.do (주식), https://www.data.go.kr/data/15094806/openapi.do (ETF).
2020-01-02부터 제공하며 기준일 다음 영업일 13시 이후에 나온다. 그날 상장돼 있던 종목을 주므로 이후 상장폐지된 종목도 남는다.
수정주가는 없지만 전일 대비(vs)가 거래소 기준가격 대비라서, 기준가격이 직전 종가와 다르면 분할·병합·권리락이 있었던 것이다.
"""

import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from urllib.parse import unquote

import httpx

from frontier_analytics.providers.base import ProviderError, ProviderInfo
from frontier_analytics.providers.http import RateLimiter, json_object, request

SOURCE = "data_go_kr"
FIRST_DAY = date(2020, 1, 2)
BASE = "https://apis.data.go.kr/1160100/"
URLS = {"stock": BASE + "GetStockSecuritiesInfoService_V3/getStockPriceInfo_V3",
        "etf": BASE + "GetSecuritiesProductInfoService_V3/getETFPriceInfo_V3"}
# 코넥스는 다루지 않는다
MARKETS = {"KOSPI": "XKRX", "KOSDAQ": "XKOS"}
PAGE_SIZE = 5000
MAX_PAGES = 20
_LIMITER = RateLimiter(0.2)

INFO = ProviderInfo(
    name="data_go_kr",
    description="금융위원회 주식시세·증권상품시세 (국내 전 종목 일봉)",
    markets=("KR",),
    datasets=("market_bars",),
    synthetic=False,
    requires_api_key=True,
    delay="다음 영업일 13시 이후",
    rate_limit="개발계정 하루 10,000건",
    storage_allowed="공공누리 제1유형 (출처표시)",
    automated_trading_allowed="명시 없음",
    verified=True,
    notes="DATA_GO_KR_API_KEY 필요. 주식시세정보와 증권상품시세정보를 각각 활용신청한다",
    source=SOURCE,
)


@dataclass(frozen=True)
class MarketRow:
    exchange: str
    symbol: str
    name: str
    asset_type: str
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: int
    # 거래소 기준가격 (전일 대비의 기준)
    base_price: Decimal
    # 상장주식수 (lstgStCnt). ETF의 상장좌수는 쓰지 않는다
    listed_shares: int | None = None

    @property
    def instrument_id(self) -> str:
        return f"{self.exchange}:{self.symbol}"

    @property
    def traded(self) -> bool:
        """거래정지된 날은 시가·고가·저가가 0으로 온다."""
        return self.volume > 0 and self.low > 0


class DataGoKrProvider:
    info = INFO

    def __init__(self, api_key: str, transport: httpx.BaseTransport | None = None, limiter: RateLimiter | None = None,
                 sleep: Callable[[float], None] = time.sleep):
        # 포털은 인코딩된 키와 원래 키를 모두 보여 준다. 어느 쪽을 넣어도 되게 원래 값으로 맞춘다
        self._key, self._limiter, self._sleep = unquote(api_key), limiter or _LIMITER, sleep
        self._client = httpx.Client(timeout=30, transport=transport)

    def fetch_market_day(self, day: date) -> list[MarketRow]:
        """그날의 전 종목. 휴장일이거나 아직 나오지 않았으면 빈 목록."""
        rows = [row for kind in URLS for row in self._fetch(kind, day)]
        kinds = {row.asset_type for row in rows}
        if rows and kinds != set(URLS):
            raise ProviderError(f"data_go_kr: only {', '.join(kinds)} prices are available for {day}")
        if len({row.instrument_id for row in rows}) != len(rows):
            raise ProviderError(f"data_go_kr: duplicate instruments on {day}")
        return rows

    def _fetch(self, kind: str, day: date) -> list[MarketRow]:
        found: list[MarketRow] = []
        received = 0
        for page in range(1, MAX_PAGES + 1):
            data = json_object(request(self._client, "data_go_kr", self._limiter, "GET", URLS[kind], sleep=self._sleep, params={
                "serviceKey": self._key, "resultType": "json", "numOfRows": str(PAGE_SIZE), "pageNo": str(page),
                "basDt": f"{day:%Y%m%d}"}), "data_go_kr")
            body = self._body(data, kind)
            items = body.get("items") or {}
            items = (items.get("item") if isinstance(items, dict) else items) or []
            items = items if isinstance(items, list) else [items]
            found += [row for item in items if (row := self._row(item, kind, day))]
            received += len(items)
            total = int(body.get("totalCount") or 0)
            if received >= total:
                return found
            if not items:
                break
        raise ProviderError(f"data_go_kr: incomplete {kind} prices on {day}")

    @staticmethod
    def _body(data: dict, kind: str) -> dict:
        failure = data.get("OpenAPI_ServiceResponse")
        if isinstance(failure, dict):
            # 오류 문구는 고정된 코드라 키가 들어 있지 않다
            code = (failure.get("cmmMsgHeader") or {}).get("returnReasonCode")
            raise ProviderError(f"data_go_kr: {kind} request rejected (code {code}; 20·30 = key not approved, 22 = daily limit)")
        response = data.get("response") or data
        header = response.get("header") or {}
        if str(header.get("resultCode")) not in ("00", "0"):
            raise ProviderError(f"data_go_kr: {kind} request failed (code {header.get('resultCode')})")
        return response.get("body") or {}

    @staticmethod
    def _row(item: dict, kind: str, day: date) -> MarketRow | None:
        try:
            exchange = "XKRX" if kind == "etf" else MARKETS.get(item["mrktCtg"])
            if exchange is None:
                return None
            if item["basDt"] != f"{day:%Y%m%d}":
                raise ProviderError(f"data_go_kr: price outside the requested date {day}")
            symbol = str(item["srtnCd"]).strip()
            symbol = symbol[1:] if len(symbol) == 7 and symbol[0] == "A" else symbol
            close, change = Decimal(str(item["clpr"])), Decimal(str(item["vs"]))
            return MarketRow(exchange, symbol, str(item["itmsNm"]).strip(), kind, Decimal(str(item["mkp"])),
                             Decimal(str(item["hipr"])), Decimal(str(item["lopr"])), close, int(item["trqu"]), close - change,
                             int(item["lstgStCnt"]) if kind == "stock" and item.get("lstgStCnt") else None)
        except (KeyError, TypeError, ValueError, InvalidOperation) as exc:
            raise ProviderError(f"data_go_kr: unexpected {kind} row ({type(exc).__name__})") from None
