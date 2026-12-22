"""경제지표 테스트: ECOS·FRED 응답 해석과 이용 가능 시각, 키 노출 방지, 개정 값 저장, 전년 대비·30일 변화."""

from datetime import date, datetime, timezone
from decimal import Decimal as D

import httpx
import pytest

from frontier_analytics.macro.models import SERIES, MacroPoint
from frontier_analytics.macro.service import changed_points, summarize
from frontier_analytics.providers.base import ProviderError
from frontier_analytics.providers.ecos import TABLES, EcosProvider
from frontier_analytics.providers.fred import SERIES_IDS, FredProvider
from frontier_analytics.providers.http import RateLimiter

NOW = datetime(2026, 12, 22, 3, 0, tzinfo=timezone.utc)
FAST = RateLimiter(0)


def _ecos(handler):
    return EcosProvider("ECOSKEY", httpx.MockTransport(handler), FAST, lambda _: None, lambda: NOW)


def test_every_series_is_defined_once():
    assert set(TABLES) | set(SERIES_IDS) == set(SERIES) and not set(TABLES) & set(SERIES_IDS)


def test_ecos_values_and_availability():
    paths = []

    def handler(request):
        paths.append(request.url.path)
        rows = {"901Y009": [("202610", "120.73"), ("202611", "120.4")], "722Y001": [("20261221", "3.25"), ("20261222", "3.25"), ("20261220", None)]}
        table = request.url.path.split("/")[8]
        if table not in rows:
            return httpx.Response(200, json={"RESULT": {"CODE": "INFO-200"}})
        found = [{"TIME": t, "DATA_VALUE": v} for t, v in rows[table]]
        return httpx.Response(200, json={"StatisticSearch": {"list_total_count": len(found), "row": found}})

    points = {(p.series_id, p.day): p for p in _ecos(handler).fetch_macro(date(2026, 10, 5), date(2026, 12, 22))}
    assert len(points) == 4 and points[("KR_CPI", date(2026, 11, 1))].value == D("120.4")
    assert points[("KR_CPI", date(2026, 11, 1))].available_at == datetime(2026, 12, 10, 15, tzinfo=timezone.utc)
    assert points[("KR_BASE_RATE", date(2026, 12, 21))].available_at == datetime(2026, 12, 21, 15, tzinfo=timezone.utc)
    assert points[("KR_BASE_RATE", date(2026, 12, 22))].available_at == NOW  # 당일 값은 관측한 시각
    assert paths[0].endswith("/722Y001/D/20261005/20261222/0101000") and paths[3].endswith("/901Y009/M/202610/202612/0")


def test_errors_do_not_leak_keys():
    def down(request):
        raise httpx.ConnectError(f"failed {request.url}")

    cases = [
        (_ecos(down), "ConnectError"),
        (_ecos(lambda r: httpx.Response(200, json={"RESULT": {"CODE": "INFO-100"}})), "INFO-100"),
        (_ecos(lambda r: httpx.Response(200, json={"StatisticSearch": {"list_total_count": 9, "row": []}})), "more rows"),
        (FredProvider("FREDKEY", httpx.MockTransport(down), FAST, lambda _: None), "ConnectError"),
        (FredProvider("FREDKEY", httpx.MockTransport(lambda r: httpx.Response(400, text=str(r.url))), FAST, lambda _: None), "HTTP 400"),
    ]
    for provider, message in cases:
        with pytest.raises(ProviderError, match=message) as error:
            provider.fetch_macro(date(2026, 12, 1), date(2026, 12, 22))
        assert "KEY" not in str(error.value)


def test_fred_uses_initial_release():
    seen = []

    def handler(request):
        seen.append(dict(request.url.params))
        rows = [{"date": "2026-11-01", "value": "330.1", "realtime_start": "2026-12-10"}, {"date": "2026-11-26", "value": ".", "realtime_start": "2026-11-27"}]
        return httpx.Response(200, json={"observations": rows})

    points = FredProvider("k", httpx.MockTransport(handler), FAST, lambda _: None, lambda: NOW).fetch_macro(date(2026, 11, 15), date(2026, 12, 22))
    assert len(points) == 4 and points[0].available_at == datetime(2026, 12, 11, 5, tzinfo=timezone.utc)
    assert seen[0]["output_type"] == "4" and seen[0]["observation_start"] == seen[0]["realtime_start"] == "2026-11-01"


def test_only_new_or_revised_values_are_stored():
    early = datetime(2026, 1, 1, tzinfo=timezone.utc)
    points = [MacroPoint("KR_CPI", date(2026, m, 1), D(v), "ecos", early) for m, v in ((1, "100"), (2, "101"), (3, "102"))]
    known = {("KR_CPI", date(2026, 1, 1)): D("100.000000"), ("KR_CPI", date(2026, 2, 1)): D("100.9")}
    new = changed_points(points, known, NOW)
    # 2월은 개정된 값이라 지금부터, 3월은 처음 보는 값이라 발표 시각부터 알 수 있었다
    assert [(p.day.month, p.available_at) for p in new] == [(2, NOW), (3, early)]


def test_summary_changes():
    cpi = summarize("KR_CPI", "ecos", {date(2025, 11, 1): D("100"), date(2026, 10, 1): D("101"), date(2026, 11, 1): D("102.5")}, False)
    assert (cpi["date"], cpi["yoy"], cpi["change_30d"]) == (date(2026, 11, 1), D("0.025"), None)
    assert summarize("KR_CPI", "ecos", {date(2026, 11, 1): D("102.5")}, False)["yoy"] is None
    rate = {date(2026, 11, 1): D("3.5"), date(2026, 11, 20): D("3.4"), date(2026, 12, 21): D("3.25")}
    assert summarize("KR_BASE_RATE", "ecos", rate, False)["change_30d"] == D("-0.15")
    assert summarize("KR_BASE_RATE", "ecos", {date(2026, 12, 21): D("3.25")}, False)["change_30d"] is None
