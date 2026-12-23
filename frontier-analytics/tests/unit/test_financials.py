"""재무 데이터 테스트: OpenDART 주요계정(연결 우선·누적값·접수일), SEC companyfacts(보고서별 누적·전년 비교·정정), 비율 계산."""

import io
import zipfile
from datetime import date, datetime, timezone
from decimal import Decimal as D
from types import SimpleNamespace

import httpx
import pytest

from frontier_analytics.fundamentals.service import summarize
from frontier_analytics.providers.base import ProviderError
from frontier_analytics.providers.fixture import FixtureProvider
from frontier_analytics.providers.http import RateLimiter
from frontier_analytics.providers.opendart import OpenDartProvider
from frontier_analytics.providers.opendart_financials import parse_accounts, parse_corp_codes, parse_share_count
from frontier_analytics.providers.sec_edgar import SecEdgarProvider
from frontier_analytics.providers.sec_financials import parse_company_facts
from frontier_analytics.api.schemas import FinancialsIngestRequest

NOW = datetime(2026, 12, 22, 3, 0, tzinfo=timezone.utc)
FAST = RateLimiter(0)
SAMSUNG = {"005930": "XKRX:005930"}


def _row(account, amount, *, fs="CFS", sj="IS", add=None, before=None, before_add=None, report="11014", number="20261114000123"):
    return {"rcept_no": number, "stock_code": "005930", "reprt_code": report, "account_nm": account, "fs_div": fs, "sj_div": sj,
            "thstrm_dt": "2026.09.30 현재" if sj == "BS" else "2026.07.01 ~ 2026.09.30", "thstrm_amount": amount,
            "thstrm_add_amount": add, "frmtrm_amount": before, "frmtrm_add_amount": before_add, "currency": "KRW"}


def test_opendart_uses_consolidated_cumulative_amounts():
    rows = [
        _row("매출액", "1", fs="OFS", add="2"),
        _row("매출액", "80,000", add="230,000", before="70,000", before_add="200,000"),
        _row("영업이익(손실)", "-5", add="-1,200", before_add="-"),
        _row("당기순이익", "7", add=""),  # 누적값이 없으면 3개월 값으로 대신하지 않는다
        _row("자산총계", "500,000", sj="BS"), _row("부채총계", "100,000", sj="BS"), _row("자본총계", "400,000", sj="BS"),
        _row("이익잉여금", "1", sj="BS"),
    ]
    (r,) = parse_accounts(rows, SAMSUNG, NOW)
    assert (r.period_end, r.months, r.basis, r.report_id) == (date(2026, 9, 30), 9, "consolidated", "20261114000123")
    assert r.values == {"revenue": D(230000), "operating_income": D(-1200), "assets": D(500000), "liabilities": D(100000),
                        "equity": D(400000)}
    assert r.prior == {"revenue": D(200000)}
    # 접수일(한국 시간 11월 14일)이 끝난 시각부터 알 수 있었던 것으로 본다
    assert r.available_at == datetime(2026, 11, 14, 15, tzinfo=timezone.utc)


def test_opendart_annual_first_quarter_and_separate_fallback():
    balance = _row("자산총계", "10", fs="OFS", sj="BS")
    annual, q1 = ([{**balance, "reprt_code": code}, _row("매출액", "300", fs="OFS", before="250", report=code)] for code in ("11011", "11013"))
    for rows, months in ((annual, 12), (q1, 3)):
        (r,) = parse_accounts(rows, SAMSUNG, NOW)
        assert (r.basis, r.months, r.values["revenue"], r.prior["revenue"]) == ("separate", months, D(300), D(250))
    assert parse_accounts([_row("매출액", "1", add="1")], SAMSUNG, NOW) == []  # 결산일을 알 수 없다
    with pytest.raises(ProviderError):
        parse_accounts([_row("매출액", "abc", add="abc")], SAMSUNG, NOW)


def _corp_zip():
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("CORPCODE.xml", "<result><list><corp_code>00126380</corp_code><corp_name>삼성전자</corp_name><stock_code>005930</stock_code>"
                         "</list><list><corp_code>00000001</corp_code><stock_code> </stock_code></list></result>")
    return buffer.getvalue()


def test_opendart_fetch_requests_and_errors():
    calls = []

    def handler(request):
        if request.url.path.endswith("corpCode.xml"):
            return httpx.Response(200, content=_corp_zip())
        calls.append(dict(request.url.params))
        if request.url.params["reprt_code"] != "11014" or request.url.params["bsns_year"] != "2026":
            return httpx.Response(200, json={"status": "013"})
        if request.url.path.endswith("stockTotqySttus.json"):
            rows = [{"se": kind, "rcept_no": "20261114000123", "stlm_dt": "2026-09-30", "distb_stock_co": count}
                    for kind, count in [("보통주", "2,000"), ("우선주", "100"), ("합계", "2,100")]]
        else:
            rows = [_row("매출액", "1", add="3"), _row("자산총계", "5", sj="BS")]
        return httpx.Response(200, json={"status": "000", "list": rows})

    provider = OpenDartProvider("DARTKEY", httpx.MockTransport(handler), FAST, lambda _: None, lambda: NOW)
    reports = provider.fetch_financials(["XKRX:005930", "XKRX:999999", "XNAS:AAPL"], date(2025, 12, 22))
    assert [r.values["revenue"] for r in reports] == [D(3)]
    assert (reports[0].shares_outstanding, reports[0].shares_cover_company) == (2000, False)
    assert parse_share_count([{"se": "보통주", "rcept_no": "old", "stlm_dt": "2026-09-30", "distb_stock_co": "3"}],
                             reports[0]) is None
    assert provider.warnings == ["opendart: no corp code for XKRX:999999"]
    assert {c["corp_code"] for c in calls} == {"00126380"}
    # 2026년 사업보고서는 아직 나올 수 없으므로 묻지 않는다
    assert len(calls) == 8 and ("2026", "11011") not in {(c["bsns_year"], c["reprt_code"]) for c in calls}
    calls.clear()
    bulk = OpenDartProvider("DARTKEY", httpx.MockTransport(handler), FAST, lambda _: None, lambda: NOW,
                            include_share_counts=False)
    (report,) = bulk.fetch_financials(["XKRX:005930"], date(2025, 12, 22))
    assert report.values == reports[0].values and report.shares_outstanding is None and len(calls) == 7
    assert "include_share_counts" not in FinancialsIngestRequest(provider="opendart").model_dump(mode="json")
    assert FinancialsIngestRequest(provider="opendart", include_share_counts=False).model_dump(mode="json")["include_share_counts"] is False
    with pytest.raises(ProviderError, match="status 010"):
        parse_corp_codes(b"<result><status>010</status></result>")


def _fact(end, val, accn, start=None, form="10-Q", filed="2026-08-01"):
    return {"end": end, "val": val, "accn": accn, "form": form, "filed": filed, "fy": 2026, "fp": "Q2", **({"start": start} if start else {})}


def _facts(**concepts):
    return {"facts": {"us-gaap": {name: {"units": {"USD": facts}} for name, facts in concepts.items()}}}


def test_sec_report_uses_year_to_date_and_prior_year():
    def income(scale):
        return [
            _fact("2026-06-27", 30 * scale, "a", "2026-03-29"), _fact("2026-06-27", 70 * scale, "a", "2025-12-28"),
            _fact("2025-06-28", 25 * scale, "a", "2025-03-30"), _fact("2025-06-28", 56 * scale, "a", "2024-12-29"),
        ]

    data = _facts(
        RevenueFromContractWithCustomerExcludingAssessedTax=income(10), NetIncomeLoss=income(1),
        OperatingIncomeLoss=[_fact("2026-06-27", 5, "a", "2026-03-29")],  # 3개월 값만 있으면 누적값과 섞지 않는다
        Assets=[_fact("2026-06-27", 900, "a"), _fact("2025-09-27", 800, "a")], Liabilities=[_fact("2026-06-27", 600, "a")],
        StockholdersEquity=[_fact("2026-06-27", 300, "a")])
    data["facts"]["us-gaap"]["CommonStockSharesOutstanding"] = {"units": {"shares": [_fact("2026-06-27", 800, "a")]}}
    (r,) = parse_company_facts(data, "XNAS:AAPL", date(2025, 1, 1), NOW)
    assert (r.period_end, r.months, r.currency) == (date(2026, 6, 27), 6, "USD")
    assert r.values == {"revenue": D(700), "net_income": D(70), "assets": D(900), "liabilities": D(600), "equity": D(300)}
    assert r.prior == {"revenue": D(560), "net_income": D(56)}
    assert r.shares_outstanding == 800 and r.shares_cover_company
    (ambiguous,) = parse_company_facts(data, "XNAS:AAPL", date(2025, 1, 1), NOW, single_class=False)
    assert ambiguous.shares_outstanding is None
    assert r.available_at == datetime(2026, 8, 2, 4, tzinfo=timezone.utc)  # 뉴욕 시간으로 제출일이 끝난 시각
    assert parse_company_facts(data, "XNAS:AAPL", date(2026, 7, 1), NOW) == []


def test_sec_ignores_partial_amendments_and_other_forms():
    data = _facts(
        NetIncomeLoss=[_fact("2025-12-31", 12, "k", "2025-01-01", "10-K", "2026-02-01"), _fact("2025-12-31", 13, "k2", "2025-01-01", "10-K/A", "2026-03-01"),
                       _fact("2025-12-31", 14, "p", "2025-01-01", "8-K", "2026-04-01")],
        Assets=[_fact("2025-12-31", 99, "k", form="10-K", filed="2026-02-01")])
    (r,) = parse_company_facts(data, "XNYS:X", date(2025, 1, 1), NOW)
    assert (r.report_id, r.months, r.values["net_income"]) == ("k", 12, D(12))
    assert parse_company_facts({"facts": {}}, "XNYS:X", date(2025, 1, 1), NOW) == []
    with pytest.raises(ProviderError):
        parse_company_facts({}, "XNYS:X", date(2025, 1, 1), NOW)


def test_sec_fetch_skips_companies_without_data():
    def handler(request):
        if request.url.host == "www.sec.gov":
            return httpx.Response(200, json={"fields": ["cik", "ticker"], "data": [[1, "AAA"]]})
        return httpx.Response(404)

    provider = SecEdgarProvider("T t@example.com", httpx.MockTransport(handler), FAST, lambda _: None, lambda: NOW)
    assert provider.fetch_financials(["XNAS:AAA", "XNAS:BBB", "XKRX:005930"], date(2025, 1, 1)) == []
    assert provider.warnings == ["sec_edgar: no financial data for XNAS:AAA", "sec_edgar: no CIK for XNAS:BBB"]


def test_ratios_leave_meaningless_values_empty():
    def record(values, prior):
        return SimpleNamespace(report_id="r", source="s", period_end=date(2026, 9, 30), months=9, basis="consolidated", currency="KRW",
                               available_at=NOW, values=values, prior=prior)

    good = summarize(record({"revenue": "230", "operating_income": "23", "liabilities": "50", "equity": "200"}, {"revenue": "200", "operating_income": "-5"}))
    assert (good["revenue_growth"], good["operating_margin"], good["debt_ratio"]) == (D("0.15"), D("0.1"), D("0.25"))
    assert good["operating_income_growth"] is None and good["net_income"] is None  # 전년이 적자면 증가율이 뜻을 잃는다
    assert summarize(record({"liabilities": "50", "equity": "-1"}, {}))["debt_ratio"] is None


def test_fixture_reports_are_published_after_quarter_end():
    reports = FixtureProvider(observed_at=NOW).fetch_financials(["XKRX:005930"], date(2025, 12, 1))
    assert [(r.period_end.year, r.months) for r in reports] == [(2025, 12), (2026, 3), (2026, 6), (2026, 9)]
    assert all(r.available_at <= NOW and r.available_at.date() > r.period_end for r in reports)
