"""KIS 당일 1분봉 조회 테스트 (가짜 응답): 쪽 넘기기, 끝나지 않은 분 제외, 이어 받기, 지난 날 거절, 이상한 응답 처리."""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import httpx
import pytest

from frontier_analytics.providers.base import ProviderError
from frontier_analytics.providers.http import RateLimiter
from frontier_analytics.providers.kis import KisProvider, TokenCache

KST = ZoneInfo("Asia/Seoul")
OPEN = datetime(2026, 12, 24, 9, 0, tzinfo=KST)
STOCK = "XKRX:005930"


def provider(now, calls, change=None):
    """물어본 시각까지의 1분봉을 최근 것부터 30개 준다 (KIS 문서의 동작)."""
    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/oauth2/tokenP":
            return httpx.Response(200, json={"access_token": "t", "access_token_token_expired": "2099-01-01 00:00:00"})
        assert request.method == "GET" and request.headers["tr_id"] == "FHKST03010200"
        asked = datetime.combine(now.date(), datetime.strptime(request.url.params["FID_INPUT_HOUR_1"], "%H%M%S").time(), KST)
        calls.append(f"{asked:%H:%M}")
        rows, at = [], min(asked, now).replace(second=0)
        while at >= OPEN and len(rows) < 30:
            price = 70_000 + int((at - OPEN).total_seconds() // 60)
            rows.append({"stck_bsop_date": f"{at:%Y%m%d}", "stck_cntg_hour": f"{at:%H%M%S}", "stck_oprc": str(price), "stck_hgpr": str(price + 10),
                         "stck_lwpr": str(price - 10), "stck_prpr": str(price + 5), "cntg_vol": "100"})
            at -= timedelta(minutes=1)
        return httpx.Response(200, json={"rt_cd": "0", "output2": change(rows) if change else rows})

    return KisProvider("key", "secret", transport=httpx.MockTransport(handle), tokens=TokenCache(), limiter=RateLimiter(0),
                       sleep=lambda _: None, now=lambda: now)


def test_pages_back_to_the_open_without_gaps_and_skips_the_running_minute():
    calls, now = [], OPEN + timedelta(minutes=95, seconds=20)
    bars = provider(now, calls).fetch_minute_bars(STOCK, now.date())
    assert [b.bar_time for b in bars] == [OPEN + timedelta(minutes=n) for n in range(95)]
    assert (bars[3].open, bars[3].high, bars[3].low, bars[3].close, bars[3].volume) == (70_003, 70_013, 69_993, 70_008, 100)
    assert len(calls) == 4


def test_continues_after_the_last_stored_minute_with_one_call():
    calls, now = [], OPEN + timedelta(minutes=95, seconds=20)
    bars = provider(now, calls).fetch_minute_bars(STOCK, now.date(), since=OPEN + timedelta(minutes=92))
    assert [b.bar_time for b in bars] == [OPEN + timedelta(minutes=93), OPEN + timedelta(minutes=94)]
    assert calls == ["10:35"]


def test_other_days_and_before_the_open_make_no_call():
    calls, now = [], OPEN + timedelta(minutes=30)
    assert provider(now, calls).fetch_minute_bars(STOCK, now.date() - timedelta(days=1)) == []
    early = OPEN - timedelta(minutes=5)
    assert provider(early, calls).fetch_minute_bars(STOCK, early.date()) == [] and calls == []


def test_us_stock_and_broken_rows_are_refused():
    now = OPEN + timedelta(minutes=10)
    with pytest.raises(ProviderError, match="not supported"):
        provider(now, []).fetch_minute_bars("XNAS:AAPL", now.date())
    with pytest.raises(ProviderError, match="unexpected minute bar row"):
        provider(now, [], lambda rows: [{**r, "stck_hgpr": "1"} for r in rows]).fetch_minute_bars(STOCK, now.date())
