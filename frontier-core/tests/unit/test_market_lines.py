"""업무용 시장 자료 테스트: 종목 ID 찾기, 시세·재무 문장, as_of 전달, 장애·모르는 종목 처리, 업무 실행 시 프롬프트 포함."""

import asyncio
import uuid
from types import SimpleNamespace

import httpx

from frontier_core.clients.analytics import AnalyticsClient
from frontier_core.context.gather import Limits
from frontier_core.context.market_context import (
    fetch_macro_lines,
    fetch_market_lines,
    fetch_regime_lines,
    fetch_screening_lines,
    mentioned_instruments,
)
from frontier_core.providers.base import AIProviderError
from frontier_core.tasks import executor

REPORT = {"report_id": "r", "source": "opendart", "period_end": "2026-09-30", "months": 9, "basis": "consolidated", "currency": "KRW",
          "available_at": "2026-11-14T15:00:00Z", "revenue": "230000000", "operating_income": "-1200", "net_income": None,
          "assets": "1", "liabilities": "1", "equity": "1", "revenue_growth": "0.15", "operating_income_growth": None,
          "operating_margin": "-0.0001", "debt_ratio": "0.25"}
CONTEXT = {"instrument_id": "XKRX:005930", "name": "삼성전자", "currency": "KRW", "last_trade_date": "2026-12-21", "data_source": "kis",
           "synthetic": False, "financials": [REPORT],
           "indicators": {"close": "70000.000000", "return_1d": "-0.012", "return_5d": None, "volume_vs_avg_20": "2.345"}}


MACRO = {"series_id": "KR_BASE_RATE", "name": "한국은행 기준금리", "unit": "%", "source": "ecos", "synthetic": False,
         "date": "2026-12-20", "value": "3.250000", "change_30d": "-0.250000", "yoy": None}


REGIME = {"currency": "KRW", "instrument_id": "XKRX:069500", "last_trade_date": "2026-12-21", "data_source": "kis", "synthetic": False,
          "state": "high_volatility", "trend": "bear", "high_volatility": True, "close_vs_sma_60": "-0.041",
          "volatility_20d_annualized": 0.352}
SCREEN = {"evaluated": 2500, "matched": 2, "items": [
    {"instrument_id": "XKOS:247540", "name": "에코프로비엠", "last_trade_date": "2026-12-21", "data_source": "kis", "synthetic": False,
     "close": "200000", "avg_value_20": "12345678901.5", "volume_ratio": "1.84", "return_20d": "0.231", "return_60d": None}]}


def _fetch(handler, text="XKRX:005930 분석", **kwargs):
    client = AnalyticsClient("http://analytics", transport=httpx.MockTransport(handler))
    return asyncio.run(fetch_market_lines(client, mentioned_instruments(text, 3), False, **kwargs))


def test_finds_instrument_ids_once_in_order():
    text = "종목: XKRX:005930, XNYS:BRK.B. 비교 XKRX:005930와 XNAS:AAPL. 무시: XTKS:7203 FOOXNAS:MSFT"
    assert mentioned_instruments(text, 5) == ["XKRX:005930", "XNYS:BRK.B", "XNAS:AAPL"]
    assert mentioned_instruments(text, 1) == ["XKRX:005930"] and mentioned_instruments("없음", 3) == []


def test_lines_state_units_dates_and_missing_values():
    seen = []

    def handler(request):
        seen.append(dict(request.url.params))
        return httpx.Response(200, json=CONTEXT)

    (price, financial), info = _fetch(handler, as_of="2026-12-22T00:00:00+00:00")
    assert "2026-12-21 종가 70,000 KRW" in price and "1일 -1.2%" in price and "5일 자료 없음" in price and "2.3배" in price
    assert "누적 9개월(연결)" in financial and "매출 230,000,000 KRW(전년 대비 +15.0%)" in financial
    assert "영업이익 -1,200 KRW(전년 대비 자료 없음" in financial and "순이익 자료 없음" in financial and "부채비율 +25.0%" in financial
    assert seen == [{"as_of": "2026-12-22T00:00:00+00:00", "include_synthetic": "false"}]
    assert info == {"market_status": "ok", "market_instruments": ["XKRX:005930"]}


def test_unknown_instrument_is_skipped_and_outage_is_recorded():
    def handler(request):
        return httpx.Response(404) if "AAPL" in request.url.path else httpx.Response(200, json=CONTEXT)

    lines, info = _fetch(handler, "XNAS:AAPL XKRX:005930")
    assert len(lines) == 2 and info["market_instruments"] == ["XKRX:005930"]
    assert _fetch(lambda r: httpx.Response(500)) == ([], {"market_status": "unavailable", "market_instruments": []})
    assert _fetch(lambda r: httpx.Response(200, json={"indicators": {"close": "1"}}))[1]["market_status"] == "unavailable"


def test_market_lines_include_valuation_if_available():
    valuation = {"company_wide": True, "market_cap": "5000000", "per": None, "pbr": "1.75",
                 "shares_outstanding": 1000, "shares_period_end": "2026-09-30", "shares_source": "opendart",
                 "shares_available_at": "2026-11-15T00:00:00+09:00"}
    lines, _ = _fetch(lambda _: httpx.Response(200, json={**CONTEXT, "valuation": valuation}))
    assert "시가총액 5,000,000 KRW, 유통 주식 1,000주" in lines[-1]
    assert "PER(최근 12개월) 자료 없음, PBR 1.75배" in lines[-1]
    assert "주식 수 기준일: 2026-09-30, 출처: opendart" in lines[-1]
    partial = {**valuation, "company_wide": False, "pbr": None}
    lines, _ = _fetch(lambda _: httpx.Response(200, json={**CONTEXT, "valuation": partial}))
    assert "보통주 시가총액" in lines[-1] and "PBR 자료 없음" in lines[-1]


def test_macro_lines():
    def fetch(response):
        client = AnalyticsClient("http://a", transport=httpx.MockTransport(lambda r: response))
        return asyncio.run(fetch_macro_lines(client, False, as_of="2026-12-22T00:00:00Z"))

    cpi = {**MACRO, "name": "물가", "unit": "지수", "value": "120.400000", "change_30d": None, "yoy": "0.0213", "synthetic": True}
    (line,), info = fetch(httpx.Response(200, json=[cpi]))
    assert "물가 120.4, 전년 대비 +2.1%" in line and "합성 데이터" in line and info == {"macro_status": "ok"}
    for broken in (httpx.Response(500), httpx.Response(200, json=[{}])):
        assert fetch(broken) == ([], {"macro_status": "unavailable"})


def test_regime_and_screening_lines():
    def fetch(function, response, *args):
        seen.clear()
        client = AnalyticsClient("http://a", transport=httpx.MockTransport(lambda r: seen.append(r) or response))
        return asyncio.run(function(client, *args, as_of="2026-12-22T00:00:00Z"))

    seen = []
    unknown = {**REGIME, "state": None, "trend": None}
    (line,), info = fetch(fetch_regime_lines, httpx.Response(200, json=[REGIME, unknown]), False)
    assert "국내(XKRX:069500)" in line and "추세 하락, 변동성 높음, 60일 평균 대비 -4.1%" in line and "연 35.2%" in line
    assert info == {"regime_status": "ok"} and seen[0].url.params["as_of"] == "2026-12-22T00:00:00Z"
    lines, info = fetch(fetch_screening_lines, httpx.Response(200, json=SCREEN), 10, False)
    assert [r.url.params["currency"] for r in seen] == ["KRW", "USD"] and seen[0].url.params["as_of"] == "2026-12-22T00:00:00Z"
    assert "2,500개 중 조건을 통과한 2개" in lines[0] and "20일 +23.1%·60일 자료 없음" in lines[1] and "12,345,678,90" in lines[1]
    for broken in (httpx.Response(500), httpx.Response(200, json={"items": [{}], "evaluated": 1, "matched": 1})):
        assert fetch(fetch_regime_lines, broken, False) == ([], {"regime_status": "unavailable"})
        assert fetch(fetch_screening_lines, broken, 10, False) == ([], {"screening_status": "unavailable"})


def test_task_prompt_contains_market_data(monkeypatch):
    prompts = []

    class Provider:
        async def generate(self, request):
            prompts.append(request.messages[-1].content)
            raise AIProviderError("stop here")

    async def get(*_):
        return SimpleNamespace(is_active=True, role="cio")

    async def fail(session, task, error, final=False):
        return error

    monkeypatch.setattr(executor.service, "fail_or_retry", fail)
    task = SimpleNamespace(params={}, origin="schedule", id=uuid.uuid4(), employee_id="cio", title="점검", instruction="XKRX:005930을 분석하고 스크리닝 결과와 비교하라", as_of=None, kind="analysis",
                           trace_id=None, timeout_seconds=5)

    def handler(request):
        bodies = {"macro": [MACRO], "market-regime": [REGIME], "screener": SCREEN}
        return httpx.Response(200, json=bodies.get(request.url.path.rpartition("/")[2], CONTEXT))

    client = AnalyticsClient("http://a", transport=httpx.MockTransport(handler))
    asyncio.run(executor.execute_task(SimpleNamespace(get=get), Provider(), task, analytics_client=client, limits=Limits(instruments=3)))
    assert "<참고자료>" in prompts[0] and "[시세] 삼성전자" in prompts[0] and "[재무] 삼성전자" in prompts[0]
    assert "[경제지표] 한국은행 기준금리 3.25%, 30일 전보다 -0.25" in prompts[0]
    assert "[시장 상태] 국내" in prompts[0] and "[스크리닝] 에코프로비엠" in prompts[0]
