"""analytics 클라이언트 테스트: 정상 응답 해석, 오류·결측·이상 응답은 모두 None, 실거래 플래그 차단."""

from datetime import date
from decimal import Decimal

import httpx
import pytest
from pydantic import ValidationError

from frontier_execution.clients.analytics import AnalyticsMarketData
from frontier_execution.config import Settings

CONTEXT = {"currency": "KRW", "last_trade_date": "2026-12-22", "data_source": "kis", "synthetic": False,
           "indicators": {"close": "70500"}}


def client(status=200, body=None, seen=None):
    def handler(request):
        if seen is not None:
            seen.append(request)
        return httpx.Response(status, json=body)

    return AnalyticsMarketData(Settings(analytics_api_token="t"), transport=httpx.MockTransport(handler))


def test_quote_and_session():
    seen = []
    quote = client(body=CONTEXT, seen=seen).quote("XKRX:005930", False)
    assert (quote.price, quote.trade_date, quote.synthetic) == (Decimal(70500), date(2026, 12, 22), False)
    assert quote.avg_volume is None and quote.asset_type is None
    assert client(body={**CONTEXT, "asset_type": "etf"}).quote("XKRX:069500", False).asset_type == "etf"
    with_volume = {**CONTEXT, "indicators": {"close": "70500", "avg_volume_20": "1234.5"}}
    assert client(body=with_volume).quote("XKRX:005930", False).avg_volume == Decimal("1234.5")
    assert seen[0].headers["authorization"] == "Bearer t" and seen[0].url.params["include_synthetic"] == "false"
    assert client(body={"is_session": False}).is_session("XKRX", date(2026, 12, 25)) is False


@pytest.mark.parametrize("bad", [
    client(500, {}), client(404, {}), client(body=[]), client(body={}),
    client(body={**CONTEXT, "indicators": {"close": None}}), client(body={**CONTEXT, "indicators": {"close": "0"}}),
    client(body={**CONTEXT, "indicators": {"close": "NaN"}}), client(body={**CONTEXT, "last_trade_date": None}),
])
def test_anything_unusual_means_unknown(bad):
    assert bad.quote("XKRX:005930", False) is None
    assert bad.is_session("XKRX", date(2026, 12, 23)) is None


def test_live_trading_cannot_be_enabled():
    with pytest.raises(ValidationError):
        Settings(live_trading_enabled=True)
