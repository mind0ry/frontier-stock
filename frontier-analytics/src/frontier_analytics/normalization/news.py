"""뉴스·공시 정규화 계약: 모든 공급자는 제목·링크·시각만 담은 NewsRecord로 변환해 넘긴다. 기사 본문은 저작권 때문에 저장하지 않는다.

published_at은 발표 시각(공시는 접수일 0시, date_only=True). available_at은 실제로 알 수 있었던 가장 이른 시각이다.
"""

from dataclasses import dataclass
from datetime import datetime
from typing import Literal
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

MAX_TITLE = 300
_TRACKING = ("utm_", "fbclid", "gclid")


@dataclass(frozen=True)
class NewsRecord:
    kind: Literal["disclosure", "news"]
    source: str
    # 출처 안에서 유일한 식별자 (공시 접수번호, 기사 정규화 URL)
    external_id: str
    title: str
    url: str
    publisher: str
    published_at: datetime
    available_at: datetime
    observed_at: datetime
    date_only: bool = False
    # 공급자가 알려 준 (거래소, 종목코드). 없으면 제목에서 종목을 찾는다.
    listing: tuple[str, str] | None = None
    # 공급자가 분류를 알 수 있으면 채운다 (없으면 공시 제목으로 분류)
    category: str | None = None


def clean_title(value: str) -> str:
    return " ".join(value.split())[:MAX_TITLE]


def normalize_url(url: str) -> str | None:
    """추적용 파라미터와 #위치를 뗀 주소. http(s)가 아니면 None."""
    try:
        parts = urlsplit(url.strip())
    except ValueError:
        return None
    if parts.scheme not in ("http", "https") or not parts.netloc or len(url) > 1000:
        return None
    query = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if not k.lower().startswith(_TRACKING)]
    return urlunsplit((parts.scheme, parts.netloc.lower(), parts.path, urlencode(query), ""))
