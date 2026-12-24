"""대화·회의용 자료 모으기 테스트: 종목 이름 찾기와 앞 질문 이어받기, 뉴스·계좌 첨부, 재생 계좌 제외, 서비스 장애."""

import asyncio
import json

import httpx

from frontier_core.clients.analytics import AnalyticsClient
from frontier_core.context.gather import Limits, gather_context

NAMES = {"삼성전자": "XKRX:005930", "하이닉스": "XKRX:000660"}
ACCOUNT = {"id": "a1", "name": "주력", "currency": "KRW", "strategy": "momentum", "initial_cash": "10000000", "cash": "1000000",
           "equity": "9500000", "return": "-0.05", "allow_synthetic": False, "replay_clock": None,
           "positions": [{"instrument_id": "XKRX:005930", "quantity": 100, "avg_price": "90000", "last_price": "85000", "unrealized_pnl": "-500000"}]}
ORDER = {"side": "buy", "status": "filled", "filled_quantity": 100, "fill_price": "90000", "price_date": "2026-12-01", "created_at": "2026-12-01T00:00:00Z",
         "instrument_id": "XKRX:005930", "reject_reason": None}


def gather(text, down=(), **kwargs):
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path.removeprefix("/api/v1")
        seen.append((path, dict(request.url.params)))
        if any(path.startswith(d) for d in down):
            return httpx.Response(503)
        if path == "/instruments/mentions":
            asked = json.loads(request.content)["text"]
            return httpx.Response(200, json=[{"instrument_id": i} for n, i in NAMES.items() if n in asked])
        if path.endswith("/context"):
            instrument = path.split("/")[2]
            return httpx.Response(200, json={"instrument_id": instrument, "name": instrument, "currency": "KRW", "last_trade_date": "2026-12-23",
                                             "data_source": "kis", "indicators": {"close": "85000"}})
        if path == "/news":
            return httpx.Response(200, json=[{"kind": "disclosure", "available_at": "2026-12-23T00:00:00+00:00", "title": "자기주식 취득 결정",
                                              "publisher": "DART", "source": "opendart", "synthetic": False}])
        if path == "/paper/accounts":
            return httpx.Response(200, json=[{**ACCOUNT, "id": "r", "name": "재생", "replay_clock": "2024-01-01T00:00:00Z"},
                                             {**ACCOUNT, "id": "s", "name": "가짜", "allow_synthetic": True}, ACCOUNT])
        if path.endswith("/orders"):
            return httpx.Response(200, json=[ORDER])
        return httpx.Response(200, json=[])

    async def scenario():
        client = AnalyticsClient("http://a", transport=httpx.MockTransport(handler))
        return await gather_context(text, "cio", kwargs.pop("role", "company_analyst"), None, client, Limits(instruments=3), False,
                                    **{"from_ceo": True, **kwargs})
    return asyncio.run(scenario()), seen


def test_name_brings_price_and_disclosures():
    out, _ = gather("삼성전자 어때?")
    text = "\n".join(out.references)
    assert "[시세] XKRX:005930" in text and "[공시] 2026-12-23 자기주식 취득 결정" in text and "[모의계좌]" not in text
    assert out.info["market_instruments"] == ["XKRX:005930"] and out.info["news_status"] == "ok"


def test_follow_up_keeps_earlier_instrument_after_new_one():
    out, _ = gather("그럼 하이닉스랑 비교하면?", earlier=["삼성전자 어때?"])
    assert out.info["market_instruments"] == ["XKRX:000660", "XKRX:005930"]


def test_account_question_uses_current_real_data_accounts():
    out, seen = gather("모멘텀 계좌는 왜 손실이 났어?")
    text = "\n".join(out.references)
    assert "수익률 -5.0%" in text and "평가 손익 -500,000 KRW" in text and "100주를 90,000 KRW에 체결" in text
    assert out.info["account_ids"] == ["a1"] and "재생" not in text and "가짜" not in text
    assert not any(p == "/news" for p, _ in seen)


def test_news_question_without_instrument_reads_latest():
    out, seen = gather("오늘 주요 공시 정리해 줘")
    assert len(out.references) == 1 and all("instrument_id" not in q for p, q in seen if p == "/news")


def test_meeting_always_has_account_summary():
    out, seen = gather("반도체 비중을 늘릴까", meeting=True)
    assert [line[:6] for line in out.references] == ["[모의계좌]"] and {"/macro", "/market-regime"} <= {p for p, _ in seen}


def test_system_tasks_do_not_guess_names():
    out, seen = gather("삼성전자 공시 분석", from_ceo=False)
    assert out.references == [] and seen == []


def test_failures_are_recorded_and_do_not_stop():
    out, _ = gather("삼성전자 손실 공시", down=("/news", "/paper"))
    assert out.info["news_status"] == out.info["account_status"] == "unavailable" and "[시세]" in out.references[0]
    # 이름 찾기가 없는 예전 analytics에서는 종목 ID로만 찾는다
    out, _ = gather("XKRX:005930 어때", down=("/instruments/mentions",))
    assert out.info["market_instruments"] == ["XKRX:005930"]


def test_account_lines_use_names_and_explain_selection():
    from frontier_core.context.account_context import order_line, position_line, selection_line

    state = {"trade_date": "2026-12-01", "candidates": 200, "labels": {"jump_up": "급등"}, "picked": [{"instrument_id": "XKRX:000660"}],
             "excluded": [{"instrument_id": "XKRX:005930", "name": "삼성전자", "reasons": ["jump_up"]}]}
    line = selection_line({**ACCOUNT, "strategy_state": state})
    assert "1종목을 골랐다" in line and "삼성전자(XKRX:005930): 급등" in line and "수익 근거가 확인된 것은 아니다" in line
    assert selection_line(ACCOUNT) is None
    assert "삼성전자(XKRX:005930) 100주" in position_line(ACCOUNT, {**ACCOUNT["positions"][0], "name": "삼성전자"})
    assert "XKRX:005930 매수" in order_line(ACCOUNT, ORDER)


def test_account_line_tells_reserved_cash():
    from frontier_core.context.account_context import account_line

    assert "출금 예정 500,000" in account_line({**ACCOUNT, "reserved_cash": "500000"}) and "매수에 쓰지 않음" in account_line({**ACCOUNT, "reserved_cash": "500000"})
    assert "출금 예정" not in account_line({**ACCOUNT, "reserved_cash": "0"}) and "출금 예정" not in account_line(ACCOUNT)
