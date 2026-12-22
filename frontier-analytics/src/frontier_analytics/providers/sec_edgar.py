"""SEC EDGAR 공급자: 관심 미국 종목의 최근 제출 목록(양식·항목·접수 시각)과 재무 주요 계정(companyfacts). 원문은 받지 않고 링크만 남긴다.

키는 필요 없지만 SEC 정책상 호출자의 이름과 연락 이메일을 User-Agent로 밝혀야 한다. 사용자가 SEC_USER_AGENT에 직접 적은
값만 보내며, 비어 있으면 호출하지 않는다. 회사마다 한 번씩 조회하므로 관심 종목만 대상으로 한다.
"""

import time
from collections import Counter
from collections.abc import Callable, Sequence
from datetime import date, datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

import httpx

from frontier_analytics.fundamentals.models import FinancialReport
from frontier_analytics.normalization.news import NewsRecord, clean_title
from frontier_analytics.providers.base import ProviderError, ProviderInfo
from frontier_analytics.providers.http import RateLimiter, json_object, request
from frontier_analytics.providers.sec_financials import parse_company_facts

SOURCE = "sec_edgar"
KST = ZoneInfo("Asia/Seoul")
US_TZ = ZoneInfo("America/New_York")
TICKERS_URL = "https://www.sec.gov/files/company_tickers_exchange.json"
SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{:010d}.json"
FACTS_URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{:010d}.json"
FILING_URL = "https://www.sec.gov/Archives/edgar/data/{}/{}/{}-index.htm"
US_EXCHANGES = ("XNAS", "XNYS", "XASE", "ARCX")
# 제출 목록의 UTC 접수 시각은 공시 페이지의 미국 동부 시각과 일치한다. EDGAR 공개 지연을 반영한다.
PUBLICATION_DELAY = timedelta(minutes=3)
_LIMITER = RateLimiter(0.2)  # 공식 한도: 초당 10회

# 8-K 항목 번호 → 분류. 앞에 있는 것이 우선한다.
ITEM_CATEGORIES = (
    ("1.03", "risk"), ("3.01", "risk"), ("4.02", "risk"), ("2.02", "earnings"), ("2.01", "structure"), ("5.01", "structure"),
    ("3.02", "capital"), ("1.01", "contract"), ("1.02", "contract"), ("5.02", "management"),
)
FORM_CATEGORIES = (
    (("10-K", "10-Q", "20-F", "40-F"), "earnings"), (("NT 10-K", "NT 10-Q", "25", "15-12"), "risk"),
    (("S-1", "S-3", "F-1", "F-3", "424B"), "capital"), (("SC 13D", "SCHEDULE 13D", "SC TO", "S-4", "DEFM14A"), "structure"),
)

INFO = ProviderInfo(
    name="sec_edgar",
    description="SEC EDGAR 제출 목록·재무 주요계정 (관심 미국 종목)",
    markets=("US",),
    datasets=("news", "financials"),
    synthetic=False,
    requires_api_key=False,
    delay="거의 실시간",
    rate_limit="공식 한도 초당 10회. 0.2초 간격으로 호출",
    storage_allowed="미확인 (양식·시각·링크만 저장)",
    automated_trading_allowed="미확인",
    verified=False,
    notes="SEC_USER_AGENT에 이름과 연락 이메일 필요 (SEC 정책)",
    source=SOURCE,
)


def category(form: str, items: str) -> str | None:
    if form.startswith("8-K"):
        found = {i.strip() for i in items.split(",")}
        return next((name for item, name in ITEM_CATEGORIES if item in found), None)
    return next((name for prefixes, name in FORM_CATEGORIES if any(
        form == p or form.startswith((p + "/", p)) and not p.isdigit() for p in prefixes)), None)


class SecEdgarProvider:
    info = INFO

    def __init__(
        self, user_agent: str, transport: httpx.BaseTransport | None = None, limiter: RateLimiter | None = None,
        sleep: Callable[[float], None] = time.sleep, now: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
    ):
        self._client = httpx.Client(timeout=20, transport=transport, headers={"User-Agent": user_agent})
        self._limiter, self._sleep, self._now = limiter or _LIMITER, sleep, now
        self.warnings: list[str] = []

    def _json(self, url: str) -> dict[str, Any]:
        response = request(self._client, "sec_edgar", self._limiter, "GET", url, sleep=self._sleep)
        if response.status_code != 200:
            raise ProviderError(f"sec_edgar: HTTP {response.status_code}")
        return json_object(response, "sec_edgar")

    def _ciks(self) -> dict[str, int]:
        data = self._json(TICKERS_URL)
        try:
            cik, ticker = data["fields"].index("cik"), data["fields"].index("ticker")
            return {str(row[ticker]).upper(): int(row[cik]) for row in data["data"]}
        except (KeyError, ValueError, TypeError, IndexError) as exc:
            raise ProviderError(f"sec_edgar: unexpected ticker list ({type(exc).__name__})") from None

    def fetch_news(self, start: date, end: date, watch: Sequence[str] = ()) -> Sequence[NewsRecord]:
        self.warnings = []
        targets = [w.split(":", 1) for w in watch if w.split(":", 1)[0] in US_EXCHANGES]
        if not targets:
            return []
        ciks = self._ciks()
        records: list[NewsRecord] = []
        for exchange, symbol in targets:
            # SEC는 주식 종류를 '-'로 구분한다 (BRK.B → BRK-B)
            cik = ciks.get(symbol.replace(".", "-"))
            if cik is None:
                self.warnings.append(f"sec_edgar: no CIK for {exchange}:{symbol}")
                continue
            records += self._records(self._json(SUBMISSIONS_URL.format(cik)), cik, (exchange, symbol), start, end)
        return records

    def fetch_financials(self, instrument_ids: Sequence[str], since: date) -> Sequence[FinancialReport]:
        self.warnings = []
        targets = [i for i in instrument_ids if i.split(":", 1)[0] in US_EXCHANGES]
        ciks = self._ciks() if targets else {}
        ticker_counts = Counter(ciks.values())
        reports: list[FinancialReport] = []
        for instrument_id in targets:
            cik = ciks.get(instrument_id.split(":", 1)[1].replace(".", "-"))
            if cik is None:
                self.warnings.append(f"sec_edgar: no CIK for {instrument_id}")
                continue
            response = request(self._client, "sec_edgar", self._limiter, "GET", FACTS_URL.format(cik), sleep=self._sleep)
            if response.status_code == 404:  # XBRL 재무 자료가 없는 회사
                self.warnings.append(f"sec_edgar: no financial data for {instrument_id}")
                continue
            if response.status_code != 200:
                raise ProviderError(f"sec_edgar: HTTP {response.status_code}")
            # companyfacts는 회사 전체 값이라 여러 티커의 주식 수를 구분할 수 없다.
            found = parse_company_facts(json_object(response, "sec_edgar"), instrument_id, since, self._now(),
                                        single_class=ticker_counts[cik] == 1)
            if not found:
                self.warnings.append(f"sec_edgar: no 10-Q/10-K financials for {instrument_id}")
            reports += found
        return reports

    def _records(
        self, data: dict[str, Any], cik: int, listing: tuple[str, str], start: date, end: date
    ) -> list[NewsRecord]:
        now, result = self._now(), []
        try:
            recent, name = data["filings"]["recent"], str(data["name"])
            rows = zip(recent["accessionNumber"], recent["form"], recent["acceptanceDateTime"], recent["items"],
                       recent["primaryDocDescription"], strict=True)
            for number, form, accepted, items, description in rows:
                published = datetime.fromisoformat(accepted)
                if published.tzinfo is None:
                    published = published.replace(tzinfo=US_TZ)
                published = min(published.astimezone(timezone.utc), now)
                if not start <= published.astimezone(KST).date() <= end:
                    continue
                detail = f" (항목 {items})" if items else f" {description}" if description and description != form else ""
                result.append(NewsRecord(
                    kind="disclosure", source=SOURCE, external_id=number, title=clean_title(f"{name} {form}{detail}"),
                    url=FILING_URL.format(cik, number.replace("-", ""), number), publisher="SEC EDGAR",
                    published_at=published, available_at=min(now, published + PUBLICATION_DELAY), observed_at=now,
                    listing=listing, category=category(form, items or ""),
                ))
        except (KeyError, TypeError, ValueError, AttributeError) as exc:
            raise ProviderError(f"sec_edgar: unexpected submissions format ({type(exc).__name__})") from None
        return result
