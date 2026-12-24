"""Telegram 봇 테스트: 허용 사용자 제한, 명령 응답, 직원 대화·업무 지시·회의 요청과 결과 전달, 알림 중복 방지, 보고 시각, 토큰 노출 방지. 실제 Telegram에는 접속하지 않는다."""

import asyncio
import json
import logging
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from telegram import Update
from telegram.error import NetworkError
from telegram.request import BaseRequest

from frontier_core.telegram import alerts, messages, withdraw
from frontier_core.telegram.bot import Notifier, RedactingFormatter, build_application, report_due
from frontier_core.telegram.desk import DEFAULT_PARTICIPANTS, split_employee, split_participants
from frontier_core.telegram.reader import CoreReader

OWNER = 111
TOKEN = "123:secret-token"
NOW = datetime(2026, 12, 24, 10, 0, tzinfo=timezone.utc)

ACCOUNT = {"id": "a1", "name": "모멘텀", "currency": "KRW", "initial_cash": "10000000", "equity": "10432000", "return": "0.0432",
           "allow_synthetic": False}
US = {**ACCOUNT, "id": "u1", "name": "미국 지수", "currency": "USD", "initial_cash": "10000", "equity": "9576.5",
      "return": "-0.04235", "allow_synthetic": True}


def decision(key="d1", status="executed", **extra):
    return {"id": key, "instrument_id": "XKRX:005930", "action": "BUY", "quantity": 1000, "status": status, "rationale": "근거",
            "context_snapshot": {}, "as_of": None, "created_at": "2026-12-24T01:00:00Z", **extra}


def core_data():
    return {
        "/system": {"ai_provider": "mock", "live_trading": False, "services": {"core": True, "analytics": True, "memory": True},
                    "tasks": {"queued": 2}},
        "/market/execution": {"available": True, "kill_switch": {"engaged": False, "reason": ""}, "accounts": [], "orders": []},
        "/market/paper-accounts": [ACCOUNT, US],
        "/market/paper-accounts/a1/equity": {"points": [{"date": "2026-12-23", "equity": "10400000"}, {"date": "2026-12-24", "equity": "10432000"}]},
        "/market/paper-accounts/u1/equity": {"points": []},
        "/decisions": [decision()], "/tasks": [], "/market/jobs": [],
    }


def reader(data, calls=None):
    def handle(request: httpx.Request) -> httpx.Response:
        if calls is not None:
            calls.append(request)
        path = request.url.path.removeprefix("/api/v1")
        if request.method == "POST":
            return httpx.Response(201, json=data["POST"](path, json.loads(request.content))) if "POST" in data else httpx.Response(502)
        return httpx.Response(200, json=data[path]) if path in data else httpx.Response(502)
    return CoreReader("http://core", "core-token", transport=httpx.MockTransport(handle))


class FakeTelegram(BaseRequest):
    """보낸 메시지를 모아 두는 가짜 Telegram 서버."""

    def __init__(self):
        self.sent = []

    async def initialize(self):
        pass

    async def shutdown(self):
        pass

    @property
    def read_timeout(self):
        return 5

    async def do_request(self, url, method, request_data=None, **_):
        if url.endswith("/getMe"):
            result = {"id": 1, "is_bot": True, "first_name": "b", "username": "frontier_test_bot"}
        else:
            params = request_data.parameters
            if url.endswith("/sendChatAction"):
                return 200, b'{"ok": true, "result": true}'
            self.sent.append(params["text"])
            result = {"message_id": 9, "date": 0, "chat": {"id": params["chat_id"], "type": "private"}, "text": params["text"]}
        return 200, json.dumps({"ok": True, "result": result}).encode()


def desk_data():
    """대화·업무·회의 요청에 답하는 가짜 core. 받은 요청은 posts에 모은다."""
    data = {**core_data(), "/conversations": [], "posts": []}

    def post(path, body):
        data["posts"].append((path, body))
        if path == "/conversations":
            return {"id": f"c-{body['employee_id']}"}
        if path.endswith("/messages"):
            return {"reply": {"content": "답변", "provider": "mock", "usage": {"market_status": "unavailable", "reference_count": 0}}}
        return {"id": "x"}
    data["POST"] = post
    return data


def talk(text, data, user=OWNER, chat_type="private", key="message", calls=None):
    """메시지 하나를 봇에 넣고 봇이 보낸 답을 돌려준다."""
    async def scenario():
        telegram = FakeTelegram()
        app = build_application(TOKEN, OWNER, reader(data, calls), telegram)
        texts = [text] if isinstance(text, str) else text
        async with app:
            for number, item in enumerate(texts, 1):
                await app.process_update(update(app, item, number))
                await asyncio.sleep(0.05)  # 기다리지 않는 처리기가 끝날 시간
        return telegram.sent

    def update(app, text, number):
        message = {"message_id": number, "date": 1, "text": text, "chat": {"id": user, "type": chat_type},
                   "from": {"id": user, "is_bot": False, "first_name": "x"}}
        if key == "edited_message":
            message["edit_date"] = 2
        if text.startswith("/"):
            message["entities"] = [{"type": "bot_command", "offset": 0, "length": len(text.split()[0])}]
        return Update.de_json({"update_id": number, key: message}, app.bot)
    return asyncio.run(scenario())


def test_commands_answer_the_owner():
    data = core_data()
    status = talk("/status", data)[0]
    assert "✅ 분석·수집" in status and "실제 주문: 꺼짐" in status and "대기 2" in status
    accounts = talk("/accounts", data)[0]
    assert "10,432,000원  +432,000원 (+4.32%)" in accounts
    assert "$9,576.50  -$423.50 (-4.24%)" in accounts and "미국 지수 (합성 데이터)" in accounts
    assert "XKRX:005930 매수 1,000주 · 모의 체결" in talk("/decisions", data)[0]
    assert "12-24 기록 +32,000원" in talk("/report", data)[0]
    assert talk("/start", data) == talk("/unknown", data) == [messages.HELP]


@pytest.mark.parametrize("text", ["/accounts", "삼성전자 어때?", "/task 정리", "/meeting 주제"])
@pytest.mark.parametrize("case", [{"user": 222}, {"chat_type": "group"}, {"key": "edited_message"}])
def test_others_are_ignored_without_reading_core(case, text):
    calls = []
    assert talk(text, desk_data(), calls=calls, **case) == []
    assert calls == []


def test_queries_and_alerts_only_read():
    calls = []
    for command in ("/status", "/accounts", "/decisions", "/report", "/results"):
        talk(command, core_data(), calls=calls)
    asyncio.run(alerts.collect(reader(core_data(), calls)))
    assert {c.method for c in calls} == {"GET"}
    assert calls[0].headers["authorization"] == "Bearer core-token"


def test_core_failure_is_explained():
    assert "읽지 못했습니다" in talk("/accounts", {})[0]


def test_replay_decisions_are_hidden():
    assert "없습니다" in messages.decisions([decision(as_of="2024-01-01T00:00:00Z")])


def notifier(data, report_time=""):
    sent = []

    async def send(text):
        sent.append(text)
    return Notifier(reader(data), send, report_time, NOW), sent


def ticks(target, times=1, now=NOW):
    async def scenario():
        for _ in range(times):
            await target.tick(now)
    asyncio.run(scenario())


def test_alerts_only_new_items_once():
    data = core_data()
    data["/tasks"] = [{"id": "old", "title": "예전 실패", "error": "x", "kind": "directive", "dedupe_key": None, "run_mode": "normal"}]
    target, sent = notifier(data)
    ticks(target)
    assert sent == []  # 켜기 전에 있던 것은 알리지 않는다

    data["/tasks"] = [{"id": "t", "title": "시황", "error": "timeout", "kind": "directive", "dedupe_key": None, "run_mode": "normal"},
                      {"id": "r", "title": "재생", "error": "x", "kind": "directive", "dedupe_key": None, "run_mode": "replay"}] + data["/tasks"]
    data["/market/jobs"] = [{"id": "j", "kind": "ingest_news", "status": "failed", "error": None}]
    data["/decisions"] = [decision("d2", "proposed"), *data["/decisions"]]
    ticks(target, 3)
    assert len(sent) == 1
    assert "시황 (timeout)" in sent[0] and "ingest_news" in sent[0] and "검토 대기" in sent[0]
    assert "재생" not in sent[0] and "예전" not in sent[0]

    data["/decisions"][0]["status"] = "executed"  # 같은 판단이라도 상태가 바뀌면 알린다
    ticks(target, 2)
    assert len(sent) == 2 and "모의 체결" in sent[1]


def test_unreadable_list_does_not_repeat_alerts():
    data = core_data()
    target, sent = notifier(data)
    ticks(target)
    jobs = data.pop("/market/jobs")
    ticks(target)
    data["/market/jobs"] = jobs
    ticks(target)
    assert sent == []


def test_service_down_needs_two_failures_and_reports_recovery():
    data = core_data()
    target, sent = notifier(data)
    system = data.pop("/system")
    ticks(target)
    assert sent == []
    ticks(target, 3)
    assert sent == ["❌ 업무·판단 서비스가 응답하지 않습니다."]
    data["/system"] = system
    ticks(target, 2)
    assert sent[1:] == ["✅ 업무·판단 서비스가 다시 정상입니다."]


def test_kill_switch_and_blocked_account_alert_even_at_start():
    data = core_data()
    data["/market/execution"].update(kill_switch={"engaged": True, "reason": "점검"},
                                     accounts=[{"id": "e", "name": "계좌", "blocked_reason": "장부 불일치"}])
    target, sent = notifier(data)
    ticks(target, 2)
    assert len(sent) == 1 and "긴급 정지가 켜졌습니다: 점검" in sent[0] and "장부 불일치" in sent[0]
    data["/market/execution"]["available"] = False  # 서비스가 꺼진 것을 해제로 오해하지 않는다
    ticks(target)
    assert len(sent) == 1


def test_failed_send_is_retried():
    data = core_data()
    data["/market/execution"]["kill_switch"] = {"engaged": True, "reason": "점검"}
    attempts = []

    async def send(text):
        attempts.append(text)
        if len(attempts) == 1:
            raise NetworkError("offline")
    target = Notifier(reader(data), send, "", NOW)
    with pytest.raises(NetworkError):
        ticks(target)
    ticks(target, 2)
    assert len(attempts) == 2


def test_many_alerts_are_shortened():
    state = alerts.State(seen={"tasks": frozenset()})
    tasks = [{"id": str(i), "title": "t", "error": "e", "run_mode": "normal"} for i in range(25)]
    lines, _ = alerts.compare(state, {"system": core_data()["/system"], "tasks": tasks})
    assert len(lines) == alerts.MAX_LINES + 1 and lines[-1] == "외 15건"


def test_daily_report_once_at_korean_time():
    # 19:00 KST = 10:00 UTC
    before = NOW - timedelta(seconds=30)
    assert report_due(before, NOW, "19:00")
    assert not report_due(NOW, NOW + timedelta(hours=1), "19:00")
    assert not report_due(before, NOW, "")
    target, sent = notifier(core_data(), "19:01")
    ticks(target, now=NOW + timedelta(seconds=90))
    ticks(target, now=NOW + timedelta(seconds=150))
    assert len(sent) == 1 and "요약" in sent[0]


def test_token_never_reaches_logs():
    record = logging.LogRecord("httpx", logging.INFO, "", 0, "GET https://api.telegram.org/bot%s/getMe", (TOKEN,), None)
    text = RedactingFormatter(TOKEN).format(record)
    assert TOKEN not in text and "***" in text


def test_long_text_fits_one_message():
    assert len(messages.fit("가" * 9000)) < 4096


@pytest.mark.parametrize("text, expected", [
    ("삼성전자 어때?", (None, "삼성전자 어때?")),
    ("기업 분석가, 삼성전자 어때?", ("company-analyst", "삼성전자 어때?")),
    ("리스크관리자님 반대할 점은?", ("risk-manager", "반대할 점은?")),
    ("투자총괄", ("cio", "")),
    ("리스크: 위험은?", ("risk-manager", "위험은?")),
    ("전략 계좌는 왜 손실이야?", (None, "전략 계좌는 왜 손실이야?")),
    ("시장 분석가는 누구야?", (None, "시장 분석가는 누구야?")),
])
def test_split_employee(text, expected):
    assert split_employee(text) == expected


def test_split_participants():
    assert split_participants("기업 분석가, 리스크: 비중을 늘릴까") == (["company-analyst", "risk-manager"], "비중을 늘릴까")
    assert split_participants("안건: 비중을 늘릴까") == (DEFAULT_PARTICIPANTS, "안건: 비중을 늘릴까")


def test_questions_keep_one_conversation_per_employee():
    data = desk_data()
    sent = talk(["안녕", "기업 분석가, 삼성전자 어때?", "더 자세히", "투자총괄", "/new", "정리해 줘"], data)
    assert [(p, b.get("content")) for p, b in data["posts"]] == [
        ("/conversations", None), ("/conversations/c-cio/messages", "안녕"),
        ("/conversations", None), ("/conversations/c-company-analyst/messages", "삼성전자 어때?"),
        ("/conversations/c-company-analyst/messages", "더 자세히"),
        ("/conversations", None), ("/conversations/c-cio/messages", "정리해 줘"),
    ]
    assert sent[0].startswith("[투자총괄]\n답변") and "읽지 못한 자료: 시세·재무" in sent[0] and "시험용" in sent[0]
    assert sent[3].startswith("이제 투자총괄과 대화합니다")


def test_restart_continues_last_telegram_conversation():
    data = desk_data()
    data["/conversations"] = [{"id": "web", "employee_id": "cio", "channel": "web", "status": "open"},
                              {"id": "old", "employee_id": "risk-manager", "channel": "telegram", "status": "open"}]
    calls = []
    talk("위험은?", data, calls=calls)
    assert [p for p, _ in data["posts"]] == ["/conversations/old/messages"]
    assert calls[-1].headers["idempotency-key"] == "telegram:1:1"


def test_task_and_meeting_requests():
    data = desk_data()
    sent = talk(["/task", "/task 기업 분석가, 공시 정리해 줘", "/meeting", "/meeting 비중을 늘릴까", "/meeting 총괄: 혼자"], data)
    (task_path, task), (meeting_path, meeting) = data["posts"]
    assert (task_path, task["employee_id"], task["kind"], task["instruction"]) == ("/tasks", "company-analyst", "directive", "공시 정리해 줘")
    assert task["dedupe_key"] == "telegram:1:2" and "decision" not in task
    assert (meeting_path, meeting["topic"], meeting["background"]) == ("/meetings", "비중을 늘릴까", True)
    assert "할 일을" in sent[0] and "주제를" in sent[2] and "두 명 이상" in sent[4]


def test_request_failure_is_explained():
    data = {**desk_data()}
    del data["POST"]
    assert "처리하지 못했습니다" in talk("안녕", data)[0]


def finished(key, kind="directive", dedupe="telegram:1:1", result="결과"):
    return {"id": key, "kind": kind, "dedupe_key": dedupe, "employee_id": "company-analyst", "title": "공시 정리", "instruction": "공시 정리",
            "status": "succeeded", "result": result, "error": None, "run_mode": "normal", "created_at": "2026-12-24T01:00:00Z"}


def test_results_are_delivered_once_and_in_full():
    data = core_data()
    data["/tasks"] = [finished("old")]
    target, sent = notifier(data)
    target._state = alerts.State()
    ticks(target)
    data["/tasks"] = [finished("m", "meeting", None, "가" * 9000), finished("t"), finished("web", dedupe=None), *data["/tasks"]]
    ticks(target, 2)
    delivered = [t for t in sent if "실패" not in t]
    assert delivered[0] == "[기업 분석가 업무 완료] 공시 정리\n\n결과" and delivered[1].startswith("[회의 결과] 공시 정리")
    assert "".join(delivered[1:]).count("가") == 9000 and all(len(t) <= 4096 for t in delivered) and len(delivered) == 4
    assert "→ 결과" in talk("/results", data)[0]


STATE = {"trade_date": "2026-12-01", "candidates": 200, "avoided": {"jump_up": 1, "volatile": 0}, "labels": {"jump_up": "급등", "volatile": "변동성 상위"},
         "picked": [{"instrument_id": "XKRX:000660", "name": "SK하이닉스"}, {"instrument_id": "XKRX:035420", "name": None}],
         "excluded": [{"instrument_id": "XKRX:005930", "name": "삼성전자", "reasons": ["jump_up"]}], "unaffordable": 2}


def test_rebalance_of_market_pick_account_is_alerted_once():
    data = core_data()
    target, sent = notifier(data)
    ticks(target)
    data["/market/paper-accounts"] = [{**ACCOUNT, "strategy_state": STATE}, US]
    ticks(target, 3)
    assert len(sent) == 1
    assert "SK하이닉스, XKRX:035420" in sent[0] and "피한 종목 1개 (급등 1)" in sent[0] and "건너뛴 종목 2개" in sent[0]
    assert "가상 주문" in sent[0]

    data["/market/paper-accounts"] = [{**ACCOUNT, "strategy_state": {**STATE, "trade_date": "2027-01-04"}}, US]
    ticks(target, 2)
    assert len(sent) == 2 and "2027-01-04" in sent[1]


def test_report_shows_return_against_market():
    points = [{"date": "2026-12-22", "equity": "100"}, {"date": "2026-12-23", "equity": "110", "market_excess_return": "0.0123"}]
    text = messages.report(datetime(2026, 12, 24, tzinfo=timezone.utc), [(ACCOUNT, points)], [])
    assert "시장 대비 +1.23%p" in text


def test_holdings_show_names_and_why_stocks_were_avoided():
    position = {"instrument_id": "XKRX:000660", "name": "SK하이닉스", "quantity": 30, "market_value": "5295000", "unrealized_pnl": "165000"}
    data = core_data()
    data["/market/paper-accounts"] = [{**ACCOUNT, "positions": [position], "strategy_state": STATE}, {**US, "positions": []}]
    text = talk("/holdings", data)[0]
    assert "SK하이닉스 30주 +165,000원" in text and "2026-12-01 선정: 피한 종목 1개 - 삼성전자(급등)" in text
    assert US["name"] not in text
    data["/market/paper-accounts"] = []
    assert "보유한 종목이 없습니다" in talk("/holdings", data)[0]


def test_late_prices_are_alerted_even_at_start_and_on_recovery():
    row = {"source": "data_go_kr", "currency": "KRW", "synthetic": False, "last_trade_date": "2026-12-18", "missing_sessions": 3}
    data = core_data()
    data["/market/data-status"] = [row, {**row, "source": "kis", "missing_sessions": 1}]
    target, sent = notifier(data)
    ticks(target, 3)
    assert len(sent) == 1 and "국내 전 종목 시세(국내): 2026-12-18까지, 거래일 3일 밀림" in sent[0] and "KIS" not in sent[0]

    data["/market/data-status"] = [{**row, "last_trade_date": "2026-12-23", "missing_sessions": 0}]
    ticks(target, 2)
    assert len(sent) == 2 and "다시 최신" in sent[1]
    status = talk("/status", data)[0]
    assert "국내 전 종목 시세(국내): 2026-12-23까지" in status and "밀림" not in status


def test_important_disclosure_of_held_stock_is_alerted_once():
    def item(key, instrument, hours=1, **extra):
        return {"id": key, "kind": "disclosure", "category": "capital", "title": f"{key} 유상증자결정", "url": f"https://dart.example/{key}",
                "instrument_ids": [instrument], "available_at": (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat(), **extra}

    held = {"instrument_id": "XKRX:000660", "name": "SK하이닉스", "quantity": 1, "market_value": "1", "unrealized_pnl": "0"}
    data = core_data()
    data["/market/paper-accounts"] = [{**ACCOUNT, "positions": [held]}]
    data["/market/news"] = [item("old", "XKRX:000660")]
    target, sent = notifier(data)
    ticks(target)
    assert sent == []  # 켜기 전에 있던 공시는 알리지 않는다

    data["/market/news"] = [item("new", "XKRX:000660"), item("other", "XKRX:005930"), item("stale", "XKRX:000660", hours=30),
                            item("minor", "XKRX:000660", category=None), item("press", "XKRX:000660", kind="news"), *data["/market/news"]]
    ticks(target, 3)
    assert len(sent) == 1
    assert "보유 종목 공시 (자본): SK하이닉스" in sent[0] and "new 유상증자결정" in sent[0] and "https://dart.example/new" in sent[0]
    assert all(word not in sent[0] for word in ("other", "stale", "minor", "press"))


def test_status_tells_whether_automatic_collection_is_on():
    data = core_data()
    data["/market/data-status"] = []
    data["/market/job-schedules"] = [{"id": "a", "enabled": False}]
    assert "자동 수집 일정이 모두 꺼져 있습니다" in talk("/status", data)[0]
    data["/market/job-schedules"] = [{"id": "a", "enabled": True}, {"id": "b", "enabled": False}]
    assert "자동 수집 일정: 켜짐 1개, 꺼짐 1개" in talk("/status", data)[0]


def test_resting_month_is_explained():
    text = messages.rebalance({**ACCOUNT, "strategy_state": {**STATE, "picked": [], "resting": True, "market_trend": "bear"}})
    assert "현금으로 쉽니다" in text and "담을 종목이 없습니다" not in text


@pytest.mark.parametrize(("text", "amount", "rest"), [
    ("50만 전 종목 규칙", 500_000, "전 종목 규칙"), ("1억 5000만원", 150_000_000, ""), ("1억 5천만", 150_000_000, ""),
    ("2천만원 모멘텀", 20_000_000, "모멘텀"), ("3백만", 3_000_000, ""), ("1.5억", 150_000_000, ""), ("1만5천원", 15_000, ""),
    ("1,234,000원 모멘텀", 1_234_000, "모멘텀"), ("500000", 500_000, ""), ("0 모멘텀", 0, "모멘텀"),
    ("전 종목 50만", None, "전 종목 50만"), ("3번 계좌", None, "3번 계좌"),
])
def test_amounts_are_read_in_korean_units(text, amount, rest):
    assert withdraw.parse_amount(text) == (amount, rest)


@pytest.mark.parametrize(("text", "amount"), [
    ("50만원 출금할 거야", 500_000), ("1월에 모멘텀 계좌에서 2천만원 출금 예정", 20_000_000), ("다음 주에 300만원 뺄게", 3_000_000),
    ("현금 1,500,000원 인출하려고", 1_500_000), ("출금 취소할게", 0), ("출금 안 할래", 0),
    # 질문, 지난 일, 금액이 없거나 둘인 말은 출금 요청이 아니다
    ("50만원 출금하면 어떻게 돼?", None), ("출금 50만원 가능할까", None), ("출금할 거야", None),
    ("50만원이나 70만원 출금할 거야", None), ("삼성전자 50만원어치 분석해 줘", None), ("3종목 빼고 봐 줘", None), ("출금 취소되면 어떻게 돼?", None),
])
def test_spoken_withdrawal_is_told_apart_from_questions(text, amount):
    assert withdraw.spoken_request(text) == amount


def test_withdraw_reserves_cash_on_one_named_account():
    data = desk_data()
    done = {"account": {**ACCOUNT, "reserved_cash": "500000", "reserve_shortfall": "120000", "cash": "380000", "reserve_note": "Telegram 요청"},
            "orders": [{"instrument_id": "XKRX:000660", "name": "SK하이닉스", "quantity": 3, "status": "pending"},
                       {"instrument_id": "XKRX:005930", "name": None, "quantity": 1, "status": "rejected"}]}
    data["POST"] = lambda path, body: (data["posts"].append((path, body)), done)[1]
    sent = talk(["/withdraw", "/withdraw 50만", "/withdraw 얼마", "/withdraw 50만 없는계좌", "/withdraw 9억 모멘텀", "/withdraw 50만 모멘텀"], data)
    assert "잡아 둔 금액이 없습니다" in sent[0] and "어느 계좌인지" in sent[1] and "금액을 먼저" in sent[2]
    assert "찾지 못했습니다" in sent[3] and "보다 큰 금액" in sent[4]
    assert data["posts"] == [(f"/market/paper-accounts/{ACCOUNT['id']}/reserve", {"amount": "500000", "note": "Telegram 요청"})]
    assert "출금 예정 500,000원을 잡아 두었습니다" in sent[5] and "120,000원 모자랍니다" in sent[5]
    assert "가상 주문 1건" in sent[5] and "SK하이닉스 3주" in sent[5] and "출금했어" in sent[5]

    done["account"] = {**ACCOUNT, "reserved_cash": "0", "reserve_shortfall": "0", "cash": "500000"}
    assert "풀었습니다" in talk("/withdraw 0 모멘텀", data)[0]


def test_reserved_cash_is_reported_and_alerted_when_ready():
    waiting = {**ACCOUNT, "reserved_cash": "500000", "reserve_shortfall": "120000", "reserve_note": None}
    data = core_data()
    data["/market/paper-accounts"] = [waiting, US]
    target, sent = notifier(data)
    ticks(target)
    assert sent == []
    assert "출금 예정 500,000원" in talk("/accounts", data)[0]
    assert "500,000원 (현금 120,000원 모자람(매도 진행 중))" in talk("/withdraw", data)[0]
    assert "출금 예정 (매수에 쓰지 않는 금액)" in talk("/report", data)[0]

    data["/market/paper-accounts"] = [{**waiting, "reserve_shortfall": "0"}, US]
    ticks(target, 3)
    assert len(sent) == 1 and "출금 준비 완료" in sent[0] and "500,000원 (현금으로 준비됨)" in sent[0]


def _withdraw_data():
    data = desk_data()
    accounts = [{**ACCOUNT, "name": "전 종목 규칙", "cash": "100000"}, {**ACCOUNT, "id": "a2", "name": "전 종목 규칙 2", "cash": "9000000"}]
    data["/market/paper-accounts"] = accounts
    answer = data["POST"]

    def post(path, body):
        if not path.endswith("/reserve"):
            return answer(path, body)
        data["posts"].append((path, body))
        return {"account": {**accounts[0], "reserved_cash": body["amount"], "reserve_shortfall": "0"}, "orders": []}
    data["POST"] = post
    return data


def test_spoken_withdrawal_asks_before_doing_anything():
    data = _withdraw_data()
    sent = talk(["전 종목 규칙에서 50만원 출금할 거야", "네"], data)
    assert "전 종목 규칙에서 500,000원을 출금 예정으로" in sent[0] and "400,000원 모자라" in sent[0] and "\"네\"" in sent[0]
    assert data["posts"] == [("/market/paper-accounts/a1/reserve", {"amount": "500000", "note": "Telegram 요청"})]
    assert "잡아 두었습니다" in sent[1]


def test_spoken_withdrawal_asks_which_account_and_can_be_cancelled():
    data = _withdraw_data()
    sent = talk(["50만원 출금할 거야", "전 종목 규칙 2", "아니요", "네"], data)
    assert "어느 계좌인가요" in sent[0] and "전 종목 규칙 2에서" in sent[1] and "팔지 않아도" in sent[1] and "바꾸지 않았습니다" in sent[2]
    # 취소한 뒤의 "네"는 그냥 직원에게 한 말이다
    assert not any(path.endswith("/reserve") for path, _ in data["posts"]) and "답변" in sent[3]


def test_other_talk_drops_the_question_and_old_answers_expire():
    data = _withdraw_data()
    talk(["전 종목 규칙에서 50만원 출금할 거야", "삼성전자 어때?", "네"], data)
    assert not any(path.endswith("/reserve") for path, _ in data["posts"])

    now = [0.0]

    async def late():
        core = reader(data)
        desk = withdraw.Withdrawals(core, withdraw.Desk(core), lambda: now[0])
        assert "잡아 둘까요" in await desk.talk("전 종목 규칙에서 50만원 출금할 거야", "k")
        now[0] = withdraw.CONFIRM_SECONDS + 1
        return await desk.talk("네", "k")
    assert asyncio.run(late()) is None


def test_exact_account_name_wins_over_longer_names():
    data = _withdraw_data()
    talk("/withdraw 5만 전 종목 규칙", data)
    assert data["posts"][0][0] == "/market/paper-accounts/a1/reserve"


def test_cash_that_was_ready_from_the_start_is_not_alerted_again():
    data = core_data()
    target, sent = notifier(data)
    ticks(target)
    data["/market/paper-accounts"] = [{**ACCOUNT, "reserved_cash": "500000", "reserve_shortfall": "0"}]
    ticks(target, 3)
    assert sent == []


@pytest.mark.parametrize(("text", "expected"), [
    ("출금했어", (True, None)), ("50만원 출금 완료", (True, 500_000)), ("어제 모멘텀 계좌에서 2천만원 인출했어", (True, 20_000_000)),
    ("출금했어?", (False, None)), ("출금했으면 어떻게 돼", (False, None)), ("출금할 거야", (False, None)), ("50만원이나 70만원 출금했어", (False, None)),
])
def test_finished_withdrawal_is_recognized(text, expected):
    assert withdraw.spoken_done(text) == expected


def test_finished_withdrawal_is_recorded_after_confirmation():
    data = _withdraw_data()
    data["/market/paper-accounts"][1].update(reserved_cash="500000", reserve_shortfall="0")
    answer = {"amount": "500000", "account": {**ACCOUNT, "name": "전 종목 규칙 2", "equity": "9500000", "reserved_cash": "0"}}
    calls = []
    data["POST"] = lambda path, body: (data["posts"].append((path, body)), answer)[1]
    sent = talk(["출금했어", "네"], data, calls=calls)
    assert "전 종목 규칙 2에서 500,000원을 실제로 출금한 것으로" in sent[0] and "출금을 기록했습니다" in sent[1] and "9,500,000원" in sent[1]
    assert data["posts"] == [("/market/paper-accounts/a2/withdrawals", {"amount": "500000", "note": "Telegram 기록"})]
    assert [c.headers["Idempotency-Key"] for c in calls if c.method == "POST"] == ["telegram:1:2"]


def test_finished_withdrawal_needs_amount_and_cash():
    data = _withdraw_data()
    assert "출금한 금액을 함께" in talk("출금했어", data)[0]
    assert "현금(100,000원)보다 많아" in talk("전 종목 규칙에서 50만원 출금했어", {**data, "/market/paper-accounts": data["/market/paper-accounts"][:1]})[0]
    assert "어느 계좌인가요" in talk("5만원 출금했어", data)[0] and data["posts"] == []


def test_profit_and_report_do_not_count_withdrawal_as_loss():
    account = {**ACCOUNT, "equity": "5432000", "withdrawn": "5000000"}
    assert "+432,000원" in messages.accounts([account])
    points = [{"date": "2026-12-22", "equity": "10000000", "withdrawn": "0"}, {"date": "2026-12-23", "equity": "5432000", "withdrawn": "5000000"}]
    assert "+432,000원" in messages.report(datetime(2026, 12, 24, tzinfo=timezone.utc), [(account, points)], [])


def test_currency_narrows_accounts_and_bare_yes_keeps_the_question():
    data = _withdraw_data()
    data["/market/paper-accounts"] = [*data["/market/paper-accounts"], {**US, "equity": "10000", "cash": "10000"}]
    sent = talk(["5만원 출금할 거야", "네", "전 종목 규칙", "네"], data)
    assert "어느 계좌인가요" in sent[0] and US["name"] not in sent[0] and "계좌 이름을 그대로" in sent[1]
    assert "전 종목 규칙에서 50,000원" in sent[2] and data["posts"][0][0] == "/market/paper-accounts/a1/reserve"
    assert f"{US['name']}에서 $500.00" in talk("500달러 출금할 거야", data)[0]


def test_deposit_is_recorded_after_confirmation():
    data = _withdraw_data()
    answer = {"amount": "500000", "account": {**ACCOUNT, "name": "전 종목 규칙", "equity": "10500000"}}
    data["POST"] = lambda path, body: (data["posts"].append((path, body)), answer)[1]
    sent = talk(["입금했어", "50만원 입금했어", "전 종목 규칙", "네", "50만원 입금하면 어떻게 돼?"], data)
    assert "금액을 함께" in sent[0] and "어느 계좌인가요" in sent[1] and "500,000원을 더 넣은 것으로" in sent[2]
    assert "입금을 기록했습니다" in sent[3] and "10,500,000원" in sent[3]
    assert data["posts"][0] == ("/market/paper-accounts/a1/deposits", {"amount": "500000", "note": "Telegram 기록"})
