"""실제 공급자 어댑터 단위 테스트 (네트워크 없이 응답 대역): KIS 토큰·일봉·종목 마스터, OpenDART 목록, RSS, 비밀값 노출 방지."""

import io
import json
import logging
import zipfile
from datetime import date, datetime, timedelta, timezone

import httpx
import pytest

from frontier_analytics.check_providers import read_env
from frontier_analytics.config import Settings
from frontier_analytics.observability import configure_logging
from frontier_analytics.providers.base import ProviderError
from frontier_analytics.providers.http import RateLimiter
from frontier_analytics.providers.kis import KisProvider, TokenCache, parse_master, parse_us_master, windows
from frontier_analytics.providers.opendart import OpenDartProvider
from frontier_analytics.providers.registry import is_configured
from frontier_analytics.providers.rss import RssProvider, parse_feeds, parse_rss
from frontier_analytics.providers.sec_edgar import SecEdgarProvider, category

NOW = datetime(2026, 12, 22, 5, 0, tzinfo=timezone.utc)  # 한국 시간 14:00 (장중)
FAST = RateLimiter(0)


def _row(day, close="70000"):
    return {"stck_bsop_date": day, "stck_oprc": "69000", "stck_hgpr": "71000", "stck_lwpr": "68000", "stck_clpr": close,
            "acml_vol": "123"}


def _kis(responses, calls):
    def handler(request):
        calls.append(request)
        if request.url.path == "/oauth2/tokenP":
            expires = (datetime.now() + timedelta(days=2)).strftime("%Y-%m-%d %H:%M:%S")
            return httpx.Response(200, json={"access_token": f"t{len(calls)}", "access_token_token_expired": expires})
        return responses.pop(0)

    return KisProvider("key", "secret", "paper", httpx.MockTransport(handler), TokenCache(), FAST, lambda _: None, lambda: NOW)


def _ok(*rows):
    return httpx.Response(200, json={"rt_cd": "0", "output2": list(rows)})


def test_kis_bars_sorted_and_unfinished_day_excluded():
    calls = []
    provider = _kis([_ok(_row("20261222"), _row("20261221"), {}, _row("20261218", "68500"))], calls)
    bars = provider.fetch_daily_bars("XKRX:005930", date(2026, 12, 18), date(2026, 12, 22))
    assert [b.trade_date.day for b in bars] == [18, 21] and bars[0].close == 68500
    assert not bars[0].adjusted and bars[0].source == "kis" and bars[1].available_at.hour == 9
    query = calls[1].url.params
    assert query["FID_ORG_ADJ_PRC"] == "1" and query["FID_INPUT_ISCD"] == "005930"
    assert calls[1].headers["tr_id"] == "FHKST03010100" and calls[1].headers["authorization"] == "Bearer t1"


def test_kis_retries_expired_token_and_rate_limit_then_reuses_token():
    calls = []
    errors = [httpx.Response(500, json={"rt_cd": "1", "msg_cd": code}) for code in ("EGW00123", "EGW00201")]
    provider = _kis([*errors, _ok(), _ok()], calls)
    for _ in range(2):
        assert provider.fetch_daily_bars("XKRX:005930", date(2026, 12, 1), date(2026, 12, 2)) == []
    assert [c.url.path for c in calls].count("/oauth2/tokenP") == 2


def test_kis_errors_do_not_contain_secrets():
    def refuse(request):
        return httpx.Response(403, json={"error_code": "EGW00103", "error_description": "bad key"})

    provider = KisProvider("KEYVALUE", "SECRETVALUE", "real", httpx.MockTransport(refuse), TokenCache(), FAST)
    with pytest.raises(ProviderError, match="EGW00103") as error:
        provider.fetch_daily_bars("XKRX:005930", date(2026, 12, 1), date(2026, 12, 2))
    assert "VALUE" not in str(error.value)
    with pytest.raises(ProviderError):
        provider.fetch_daily_bars("XTKS:7203", date(2026, 12, 1), date(2026, 12, 2))


def test_windows_cover_range_without_overlap():
    parts = list(windows(date(2026, 1, 1), date(2026, 12, 31)))
    assert parts[0][0] == date(2026, 1, 1) and parts[-1][1] == date(2026, 12, 31)
    assert all(b[0] - a[1] == timedelta(days=1) for a, b in zip(parts, parts[1:]))


def test_master_file_layout():
    def line(symbol, name, group):
        return f"{symbol:<9}KR0000000000{name:<20}{group}" + "0" * 225

    text = "\n".join([line("005930", "삼성전자", "ST"), line("069500", "KODEX 200", "EF"), line("F70100034", "펀드", "BC")])
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("kospi_code.mst", text.encode("cp949"))
    items = parse_master(buffer.getvalue(), "XKRX", 227)
    assert [(i.instrument_id, i.name, i.asset_type) for i in items] == [
        ("XKRX:005930", "삼성전자", "stock"), ("XKRX:069500", "KODEX 200", "etf")]
    with pytest.raises(ProviderError):
        parse_master(b"not a zip", "XKRX", 227)


def _dart(handler):
    return OpenDartProvider("DARTKEY", httpx.MockTransport(handler), FAST, lambda _: None, lambda: NOW)


def test_opendart_pages_and_availability():
    def handler(request):
        q = request.url.params
        if q["corp_cls"] == "K":
            return httpx.Response(200, json={"status": "013", "message": "없음"})
        row = {"corp_name": "삼성전자", "report_nm": " [기재정정]주요사항보고서 ", "flr_nm": "삼성전자", "stock_code": "005930",
               "rcept_no": q["bgn_de"] + "00000" + q["page_no"], "rcept_dt": q["bgn_de"]}
        return httpx.Response(200, json={"status": "000", "total_page": 2, "list": [row]})

    records = _dart(handler).fetch_news(date(2026, 12, 21), date(2026, 12, 22))
    assert len(records) == 4 and records[0].listing == ("XKRX", "005930")
    assert records[0].title == "삼성전자 [기재정정]주요사항보고서" and records[0].url.endswith("rcpNo=20261221000001")
    # 지난 공시는 접수일이 끝난 시각, 당일 공시는 관측 시각에 알 수 있었던 것으로 본다
    assert records[0].available_at == datetime(2026, 12, 21, 15, tzinfo=timezone.utc)
    assert records[-1].available_at == NOW


def test_opendart_key_never_leaks(caplog):
    def broken(request):
        raise httpx.ConnectError(f"failed {request.url}")

    configure_logging()
    logging.getLogger().addHandler(caplog.handler)
    with pytest.raises(ProviderError) as error:
        _dart(broken).fetch_news(date(2026, 12, 22), date(2026, 12, 22))
    with pytest.raises(ProviderError, match="status 010"):
        _dart(lambda r: httpx.Response(200, json={"status": "010"})).fetch_news(date(2026, 12, 22), date(2026, 12, 22))
    assert "DARTKEY" not in str(error.value) + caplog.text
    assert "DARTKEY" not in repr(Settings(opendart_api_key="DARTKEY"))


RSS = """<rss version="2.0"><channel><title>f</title>
<item><title>삼성전자  신제품 공개</title><link>https://News.example/a?id=1&amp;utm_source=x#top</link><pubDate>Tue, 22 Dec 2026 10:00:00 +0900</pubDate></item>
<item><title>날짜 없음</title><link>https://news.example/b</link></item>
<item><title>주소 이상</title><link>javascript:alert(1)</link><pubDate>Tue, 22 Dec 2026 10:00:00 +0900</pubDate></item>
</channel></rss>"""


def test_rss_parsing_and_rejection():
    records = parse_rss(RSS.encode(), "테스트", NOW)
    assert [(r.title, r.external_id) for r in records] == [("삼성전자 신제품 공개", "https://news.example/a?id=1")]
    assert records[0].available_at == NOW
    for bad in (b"<rss", b"<!DOCTYPE rss [<!ENTITY a 'b'>]><rss/>"):
        with pytest.raises(ProviderError):
            parse_rss(bad, "테스트", NOW)
    assert parse_feeds("a=https://x.example/rss?k=v, b=http://y.example/") == [
        ("a", "https://x.example/rss?k=v"), ("b", "http://y.example/")]
    with pytest.raises(ValueError):
        parse_feeds("https://x.example/rss")


def test_rss_partial_failure_is_reported():
    def handler(request):
        return httpx.Response(200, text=RSS) if request.url.host == "good.example" else httpx.Response(404)

    feeds = [("good", "https://good.example/"), ("bad", "https://bad.example/")]
    provider = RssProvider(feeds, httpx.MockTransport(handler), FAST, lambda _: None)
    assert provider.fetch_news(date(2000, 1, 1), date(2100, 1, 1)) and "bad HTTP 404" in provider.warnings[0]
    with pytest.raises(ProviderError):
        RssProvider(feeds[1:], httpx.MockTransport(handler), FAST, lambda _: None).fetch_news(date(2026, 1, 1), date(2026, 1, 2))


def test_env_file_reads_only_provider_keys(tmp_path):
    path = tmp_path / ".env"
    path.write_text("POSTGRES_PASSWORD=x\nKIS_APP_KEY='abc=='\nKIS_ENV=\nOPENDART_API_KEY=k\n", encoding="utf-8")
    assert read_env(str(path)) == {"kis_app_key": "abc==", "opendart_api_key": "k"}
    assert json.dumps(read_env(str(path)))


def test_kis_us_daily_bars():
    calls = []
    row = {"xymd": "20261221", "open": "576.1", "high": "580", "low": "570", "clos": "576.17", "tvol": "10"}
    rows = [{**row, "xymd": "20261222"}, row, {**row, "xymd": "20261211"}, {}]
    provider = _kis([httpx.Response(200, json={"rt_cd": "0", "output2": rows})], calls)
    bars = provider.fetch_daily_bars("XNYS:BRK.B", date(2026, 12, 14), date(2026, 12, 22))
    # 22일은 미국 장이 끝나지 않았고 11일은 요청 범위 밖이다
    assert [(b.trade_date.day, str(b.close), b.currency) for b in bars] == [(21, "576.17", "USD")]
    assert bars[0].available_at == datetime(2026, 12, 21, 22, tzinfo=timezone.utc)
    query = calls[1].url.params
    assert (query["EXCD"], query["SYMB"], query["BYMD"], query["MODP"]) == ("NYS", "BRK/B", "20261222", "0")


def test_us_master_layout():
    def line(symbol, name, kind, code="   "):
        return "\t".join(["US", "23", "AMS", "아멕스", symbol, "AMS" + symbol, name, "EN", kind, "USD", *[""] * 12, code, ""])

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("AMSMST.COD", "\n".join([
            line("SPY", "SPDR", "3", "001"), line("CFR/B", "", "2"), line("VXX", "변동성", "3", "002"), "bad"]).encode("cp949"))
    items = parse_us_master(buffer.getvalue(), "XASE", "ARCX")
    assert [(i.instrument_id, i.asset_type, i.name) for i in items] == [
        ("ARCX:SPY", "etf", "SPDR"), ("XASE:CFR.B", "stock", "EN"), ("ARCX:VXX", "etn", "변동성")]
    assert items[1].external_ids["kis"] == "CFR/B" and items[1].currency == "USD"


def test_sec_filings_for_watched_us_instruments():
    seen = []

    def handler(request):
        seen.append(request)
        if request.url.host == "www.sec.gov":
            return httpx.Response(200, json={"fields": ["cik", "name", "ticker", "exchange"], "data": [[1067983, "B", "BRK-B", "NYSE"]]})
        return httpx.Response(200, json={"name": "BERKSHIRE", "filings": {"recent": {
            "accessionNumber": ["0001-26-000002", "0001-26-000001", "0001-25-000009"], "form": ["8-K", "4", "10-K"],
            "acceptanceDateTime": ["2026-12-21T21:30:00.000Z", "2026-12-21T15:00:00", "2025-02-01T00:00:00.000Z"],
            "items": ["2.02,9.01", "", ""], "primaryDocDescription": ["8-K", "FORM 4", "10-K"]}}})

    provider = SecEdgarProvider("Test test@example.com", httpx.MockTransport(handler), FAST, lambda _: None, lambda: NOW)
    records = provider.fetch_news(date(2026, 12, 21), date(2026, 12, 22), ["XNYS:BRK.B", "ARCX:SPY", "XKRX:005930"])
    assert [(r.category, r.title) for r in records] == [
        ("earnings", "BERKSHIRE 8-K (항목 2.02,9.01)"), (None, "BERKSHIRE 4 FORM 4")]
    assert records[0].listing == ("XNYS", "BRK.B") and records[0].url.endswith("/1067983/000126000002/0001-26-000002-index.htm")
    assert records[0].published_at == datetime(2026, 12, 21, 21, 30, tzinfo=timezone.utc)
    assert records[0].available_at == datetime(2026, 12, 21, 21, 33, tzinfo=timezone.utc)
    assert records[1].published_at == datetime(2026, 12, 21, 20, tzinfo=timezone.utc)
    assert provider.warnings == ["sec_edgar: no CIK for ARCX:SPY"]
    assert str(seen[1].url) == "https://data.sec.gov/submissions/CIK0001067983.json"
    assert seen[0].headers["user-agent"] == "Test test@example.com"
    seen.clear()
    assert provider.fetch_news(date(2026, 12, 21), date(2026, 12, 22), ["XKRX:005930"]) == [] and not seen


def test_sec_requires_declared_contact():
    assert not is_configured("sec_edgar", Settings()) and not is_configured("sec_edgar", Settings(sec_user_agent="no contact"))
    assert is_configured("sec_edgar", Settings(sec_user_agent="Test test@example.com"))
    assert category("10-Q/A", "") == "earnings" and category("25", "") == "risk" and category("253G2", "") is None
