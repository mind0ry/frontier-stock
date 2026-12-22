"""RSS 뉴스 공급자: 설정(NEWS_RSS_FEEDS)에 적은 피드의 제목·링크·발표 시각만 읽는다. 기본값은 비어 있어 아무 곳도 호출하지 않는다.

피드별 이용 조건은 추가하는 사람이 확인한다. 외부 XML이므로 DTD·엔티티 선언이 있거나 너무 큰 문서는 거부한다.
"""

import time
import xml.etree.ElementTree as ET
from collections.abc import Callable, Sequence
from datetime import date, datetime, timezone
from email.utils import parsedate_to_datetime
from zoneinfo import ZoneInfo

import httpx

from frontier_analytics.normalization.news import NewsRecord, clean_title, normalize_url
from frontier_analytics.providers.base import ProviderError, ProviderInfo
from frontier_analytics.providers.http import RateLimiter, request

SOURCE = "rss"
KST = ZoneInfo("Asia/Seoul")
MAX_BYTES = 5_000_000
_LIMITER = RateLimiter(1.0)

INFO = ProviderInfo(
    name="rss",
    description="설정한 RSS 2.0 피드의 뉴스 제목·링크",
    markets=("KR", "US"),
    datasets=("news",),
    synthetic=False,
    requires_api_key=False,
    delay="피드마다 다름",
    rate_limit="1초 간격으로 호출",
    storage_allowed="피드마다 확인 필요 (제목·링크만 저장)",
    automated_trading_allowed="피드마다 확인 필요",
    verified=False,
    notes="NEWS_RSS_FEEDS=이름=주소,이름=주소",
    source=SOURCE,
)


def parse_feeds(value: str) -> list[tuple[str, str]]:
    feeds = []
    for entry in filter(None, (e.strip() for e in value.split(","))):
        name, _, url = entry.partition("=")
        if not name.strip() or normalize_url(url) is None:
            raise ValueError("NEWS_RSS_FEEDS must look like name=https://...,name=https://...")
        feeds.append((name.strip()[:100], url.strip()))
    return feeds


def parse_rss(data: bytes, publisher: str, observed_at: datetime) -> list[NewsRecord]:
    upper = data.upper()
    if len(data) > MAX_BYTES or b"<!DOCTYPE" in upper or b"<!ENTITY" in upper:
        raise ProviderError(f"rss: {publisher} feed rejected (too large or has DTD)")
    try:
        root = ET.fromstring(data)
    except (ET.ParseError, ValueError, LookupError):
        raise ProviderError(f"rss: {publisher} feed is not valid XML") from None
    records = []
    for item in root.iter("item"):
        title, url = clean_title(item.findtext("title") or ""), normalize_url(item.findtext("link") or "")
        try:
            published = parsedate_to_datetime((item.findtext("pubDate") or "").strip())
        except (TypeError, ValueError):
            continue
        if not title or url is None or published.tzinfo is None:
            continue
        # 미래 시각으로 적힌 기사는 관측 시각으로 바꾼다
        published = min(published.astimezone(timezone.utc), observed_at)
        records.append(NewsRecord(kind="news", source=SOURCE, external_id=url, title=title, url=url,
                                  publisher=publisher, published_at=published, available_at=observed_at,
                                  observed_at=observed_at))
    return records


class RssProvider:
    info = INFO

    def __init__(
        self, feeds: Sequence[tuple[str, str]], transport: httpx.BaseTransport | None = None,
        limiter: RateLimiter | None = None, sleep: Callable[[float], None] = time.sleep,
    ):
        self._feeds, self._limiter, self._sleep = feeds, limiter or _LIMITER, sleep
        self._client = httpx.Client(timeout=15, transport=transport, follow_redirects=True)

    def fetch_news(self, start: date, end: date, watch: Sequence[str] = ()) -> Sequence[NewsRecord]:
        """피드 하나가 실패해도 나머지는 받는다. 모두 실패하면 오류다."""
        records: list[NewsRecord] = []
        errors: list[str] = []
        for name, url in self._feeds:
            try:
                response = request(self._client, f"rss: {name}", self._limiter, "GET", url, sleep=self._sleep)
                if response.status_code != 200:
                    raise ProviderError(f"rss: {name} HTTP {response.status_code}")
                records += parse_rss(response.content, name, datetime.now(timezone.utc))
            except ProviderError as exc:
                errors.append(str(exc))
        if errors and len(errors) == len(self._feeds):
            raise ProviderError("; ".join(errors))
        self.warnings = errors
        return [r for r in records if start <= r.published_at.astimezone(KST).date() <= end]
