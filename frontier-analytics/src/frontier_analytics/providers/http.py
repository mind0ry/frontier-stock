"""실제 공급자 HTTP 공통 처리: 호출 간격 제한, 일시 오류 재시도, 비밀값이 섞이지 않는 오류 변환.

인증키가 URL이나 헤더에 들어가므로 httpx 예외 문구(URL 포함)를 그대로 쓰지 않는다. 오류에는 공급자 이름과 종류만 남긴다.
"""

import threading
import time
from collections.abc import Callable
from typing import Any

import httpx

from frontier_analytics.providers.base import ProviderError

MAX_ATTEMPTS = 3


class RateLimiter:
    """호출 사이 최소 간격을 지킨다 (한 프로세스 안에서 스레드 안전)."""

    def __init__(self, min_interval: float, sleep: Callable[[float], None] = time.sleep):
        self._interval, self._sleep = min_interval, sleep
        self._lock, self._next = threading.Lock(), 0.0

    def wait(self) -> None:
        with self._lock:
            now = time.monotonic()
            if (delay := self._next - now) > 0:
                self._sleep(delay)
            self._next = max(now, self._next) + self._interval


def request(
    client: httpx.Client, provider: str, limiter: RateLimiter, method: str, url: str,
    sleep: Callable[[float], None] = time.sleep, **kwargs: Any,
) -> httpx.Response:
    """연결 오류와 429·502·503·504는 재시도한다. 그 밖의 응답은 상태 코드와 관계없이 호출자가 해석한다."""
    problem = ""
    for attempt in range(MAX_ATTEMPTS):
        if attempt:
            sleep(2.0**attempt)
        limiter.wait()
        try:
            response = client.request(method, url, **kwargs)
        except httpx.HTTPError as exc:
            problem = type(exc).__name__
            continue
        if response.status_code in (429, 502, 503, 504):
            problem = f"HTTP {response.status_code}"
            continue
        return response
    raise ProviderError(f"{provider}: request failed ({problem})")


def json_object(response: httpx.Response, provider: str) -> dict[str, Any]:
    try:
        data = response.json()
    except ValueError:
        data = None
    if not isinstance(data, dict):
        raise ProviderError(f"{provider}: unexpected response (HTTP {response.status_code})")
    return data
