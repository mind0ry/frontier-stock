"""OpenDART 공시 공급자: 유가증권·코스닥 상장사의 공시 목록(제목·접수번호·제출인)과 정기보고서 주요 계정.
원문은 받지 않고 공시 뷰어 링크만 남긴다.

규격: https://opendart.fss.or.kr/guide/detail.do?apiGrpCd=DS001&apiId=2019001 . 접수 '시각'은 제공되지 않아
당일에 수집하면 관측 시각을, 지난 공시는 접수일이 끝난 시각을 '알 수 있었던 시각'으로 본다(미래 정보가 섞이지 않는 쪽).
"""

import time
from collections.abc import Callable, Sequence
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from datetime import time as clock
from zoneinfo import ZoneInfo

import httpx

from frontier_analytics.fundamentals.models import FinancialReport
from frontier_analytics.normalization.news import NewsRecord, clean_title
from frontier_analytics.providers.base import ProviderError, ProviderInfo
from frontier_analytics.providers.http import RateLimiter, json_object, request
from frontier_analytics.providers.opendart_financials import REPORTS, parse_accounts, parse_corp_codes, parse_share_count

SOURCE = "opendart"
KST = ZoneInfo("Asia/Seoul")
LIST_URL = "https://opendart.fss.or.kr/api/list.json"
VIEWER_URL = "https://dart.fss.or.kr/dsaf001/main.do?rcpNo={}"
MARKETS = {"Y": "XKRX", "K": "XKOS"}
CORP_CODE_URL = "https://opendart.fss.or.kr/api/corpCode.xml"
ACCOUNTS_URL = "https://opendart.fss.or.kr/api/fnlttMultiAcnt.json"
SHARES_URL = "https://opendart.fss.or.kr/api/stockTotqySttus.json"
MAX_PAGES = 100
# 주요계정 한 번에 조회할 수 있는 회사 수 (공식 한도)
ACCOUNTS_BATCH = 100
_LIMITER = RateLimiter(0.2)

INFO = ProviderInfo(
    name="opendart",
    description="OpenDART 전자공시 목록·재무 주요계정 (유가증권·코스닥)",
    markets=("KR",),
    datasets=("news", "financials"),
    synthetic=False,
    requires_api_key=True,
    delay="접수 시각은 제공되지 않음 (날짜만)",
    rate_limit="공식 안내: 일반적으로 20,000건 이상 요청 시 제한",
    storage_allowed="미확인 (제목·접수번호·링크만 저장)",
    automated_trading_allowed="미확인",
    verified=False,
    notes="OPENDART_API_KEY 필요",
    source=SOURCE,
)


class OpenDartProvider:
    info = INFO

    def __init__(
        self, api_key: str, transport: httpx.BaseTransport | None = None, limiter: RateLimiter | None = None,
        sleep: Callable[[float], None] = time.sleep, now: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
        *, include_share_counts: bool = True,
    ):
        self._key, self._limiter, self._sleep, self._now = api_key, limiter or _LIMITER, sleep, now
        self._client = httpx.Client(timeout=15, transport=transport)
        self._include_share_counts = include_share_counts
        self.warnings: list[str] = []

    def _page(self, day: date, market: str, page: int) -> tuple[list[dict], int]:
        data = json_object(request(self._client, "opendart", self._limiter, "GET", LIST_URL, sleep=self._sleep, params={
            "crtfc_key": self._key, "bgn_de": f"{day:%Y%m%d}", "end_de": f"{day:%Y%m%d}", "corp_cls": market,
            # 수집 중 새 공시가 들어와도 페이지가 밀리지 않도록 오래된 것부터 받는다
            "sort": "date", "sort_mth": "asc", "page_no": str(page), "page_count": "100"}), "opendart")
        status = str(data.get("status"))
        if status == "013":  # 조회된 데이터 없음
            return [], 0
        if status != "000":
            raise ProviderError(f"opendart: list failed (status {status})")
        return data.get("list") or [], int(data.get("total_page") or 1)

    def fetch_news(self, start: date, end: date, watch: Sequence[str] = ()) -> Sequence[NewsRecord]:
        self.warnings = []
        records: dict[str, NewsRecord] = {}
        for offset in range((end - start).days + 1):
            day = start + timedelta(days=offset)
            for market in MARKETS:
                page, total = 1, 1
                while page <= total:
                    if page > MAX_PAGES:
                        raise ProviderError(f"opendart: too many pages on {day}")
                    rows, total = self._page(day, market, page)
                    if not rows and (page > 1 or total):
                        raise ProviderError(f"opendart: incomplete disclosure list on {day}")
                    for row in rows:
                        record = self._record(row, market)
                        if record.published_at.date() != day:
                            raise ProviderError(f"opendart: disclosure outside the requested date {day}")
                        records[record.external_id] = record
                    page += 1
        return list(records.values())

    def _record(self, row: dict, market: str) -> NewsRecord:
        try:
            received = datetime.combine(datetime.strptime(row["rcept_dt"], "%Y%m%d").date(), clock(0), KST)
            number, symbol = row["rcept_no"], (row.get("stock_code") or "").strip()
            title = clean_title(f"{row['corp_name']} {row['report_nm']}")
        except (KeyError, TypeError, ValueError) as exc:
            raise ProviderError(f"opendart: unexpected list row ({type(exc).__name__})") from None
        now = self._now()
        return NewsRecord(
            kind="disclosure", source=SOURCE, external_id=number, title=title, url=VIEWER_URL.format(number),
            publisher=clean_title(row.get("flr_nm") or "")[:100], published_at=received,
            available_at=max(received, min(now, received + timedelta(days=1))), observed_at=now, date_only=True,
            listing=(MARKETS[market], symbol) if symbol else None,
        )

    def fetch_financials(self, instrument_ids: Sequence[str], since: date) -> Sequence[FinancialReport]:
        self.warnings = []
        instruments = {i.partition(":")[2]: i for i in instrument_ids if i.partition(":")[0] in MARKETS.values()}
        if not instruments:
            return []
        codes = parse_corp_codes(
            request(self._client, "opendart", self._limiter, "GET", CORP_CODE_URL, sleep=self._sleep,
                    params={"crtfc_key": self._key}).content)
        self.warnings = [f"opendart: no corp code for {i}" for s, i in instruments.items() if s not in codes]
        targets = [codes[s] for s in instruments if s in codes]
        now, reports = self._now(), []
        today = now.astimezone(KST).date()
        for year in range(since.year, today.year + 1):
            for code, months in REPORTS.items():
                # 결산월이 12월이 아닌 회사도 있어 사업연도만으로 거르고, 기간은 응답에서 확인한다
                if (year, months) >= (today.year, today.month):
                    continue
                for i in range(0, len(targets), ACCOUNTS_BATCH):
                    rows = self._accounts(targets[i:i + ACCOUNTS_BATCH], year, code)
                    for report in parse_accounts(rows, instruments, now):
                        if report.period_end < since:
                            continue
                        if self._include_share_counts:
                            corp = codes[report.instrument_id.partition(":")[2]]
                            shares = parse_share_count(self._report_rows(SHARES_URL, corp, year, code), report)
                            if shares is not None:
                                report = replace(report, shares_outstanding=shares[0], shares_cover_company=shares[1])
                        reports.append(report)
        return reports

    def _accounts(self, corp_codes: Sequence[str], year: int, report: str) -> list[dict]:
        return self._report_rows(ACCOUNTS_URL, ",".join(corp_codes), year, report)

    def _report_rows(self, url: str, corp_codes: str, year: int, report: str) -> list[dict]:
        data = json_object(request(self._client, "opendart", self._limiter, "GET", url, sleep=self._sleep, params={
            "crtfc_key": self._key, "corp_code": corp_codes, "bsns_year": str(year), "reprt_code": report}), "opendart")
        status = str(data.get("status"))
        if status == "013":
            return []
        if status != "000":
            endpoint = "accounts" if url == ACCOUNTS_URL else "share count"
            raise ProviderError(f"opendart: {endpoint} failed (status {status})")
        return data.get("list") or []
