"""Telegram 메시지 문구: core 조회 결과를 짧은 한국어 문장으로 바꾼다. 외부에서 온 글이 섞이므로 서식 없는 글자로만 보낸다."""

from datetime import datetime
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

KST = ZoneInfo("Asia/Seoul")
# Telegram 메시지 한 개의 최대 길이는 4096자다
MAX_LENGTH = 4000
MARKETS = {"KRW": "국내", "USD": "미국"}
SERVICES = {"core": "업무·판단", "analytics": "분석·수집", "memory": "기억"}
DATA_SOURCES = {"data_go_kr": "국내 전 종목 시세", "kis": "KIS 시세", "fixture-synthetic": "합성 시세"}
CATEGORIES = {"earnings": "실적", "risk": "위험", "capital": "자본", "contract": "계약", "structure": "합병·분할·지분",
              "management": "경영진",              "dividend": "배당", "legal": "소송", "inquiry": "조회공시"}
# 시세가 이만큼의 거래일 넘게 밀리면 알린다 (정기 수집 전 몇 시간은 1일이 밀려 보인다)
STALE_SESSIONS = 2
ACTIONS = {"BUY": "매수", "ADD": "추가 매수", "HOLD": "보유", "SELL": "매도", "WAIT": "관망"}
STATUSES = {
    "proposed": "검토 대기", "approved": "승인", "rejected": "거절", "submitted": "주문 진행 중", "shadowed": "검증만 함",
    "executed": "모의 체결", "execution_failed": "체결 실패", "recorded": "기록만",
}
TASK_STATUSES = {"queued": "대기", "running": "진행 중", "succeeded": "완료", "failed": "실패", "cancelled": "취소"}
HELP = """Frontier Stock 봇입니다. 주문, 투자 판단 승인, 설정 변경은 할 수 없습니다.

그냥 글을 보내면 지금 대화 중인 직원이 답합니다.
직원을 바꾸려면 이름을 먼저 쓰세요.
예) 기업 분석가, 삼성전자 실적 어때?

직원: 투자총괄, 시장 분석가, 기업 분석가, 리스크 관리자, 전략 연구원

/task 할 일 — 업무 지시. 끝나면 결과를 보냅니다
/meeting 주제 — 회의. 끝나면 결론을 보냅니다
예) /meeting 기업 분석가, 리스크 관리자: 반도체 비중을 늘릴까
/results 최근 업무·회의 결과
/new 지금 직원과 새 대화 시작

/status 시스템 상태
/accounts 모의투자 수익
/holdings 보유 종목과 이번에 고른 종목
/withdraw 금액 [계좌 이름] — 출금 예정 금액 잡아 두기 (0이면 해제)
  "모멘텀 계좌에서 50만원 출금할 거야"라고 말해도 됩니다
  실제로 출금한 뒤에는 "출금했어", 돈을 더 넣었으면 "50만원 입금했어"라고 보내 주세요
/decisions 최근 투자 판단
/report 오늘 요약"""


def clip(text: str, limit: int) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def fit(text: str) -> str:
    return text if len(text) <= MAX_LENGTH else text[:MAX_LENGTH] + "\n… 나머지는 화면에서 확인하세요."


def with_particle(name: str) -> str:
    """받침에 맞춰 "과" 또는 "와"를 붙인다."""
    return name + ("과" if (ord(name[-1]) - 0xAC00) % 28 else "와")


def parts(text: str) -> list[str]:
    """직원의 답은 자르지 않고 여러 메시지로 나눈다. 되도록 줄이 끝나는 곳에서 나눈다."""
    result = []
    while len(text) > MAX_LENGTH:
        cut = text.rfind("\n", MAX_LENGTH // 2, MAX_LENGTH)
        cut = cut if cut > 0 else MAX_LENGTH
        result.append(text[:cut])
        text = text[cut:].lstrip("\n")
    return result + [text] if text else result


def reply(name: str, message: dict[str, Any]) -> str:
    """직원의 답. 자료 없이 한 답을 근거 있는 답으로 오해하지 않게 빠진 자료를 알린다."""
    usage = message["usage"]
    missing = [label for key, label in (("market_status", "시세·재무"), ("news_status", "뉴스·공시"), ("account_status", "모의계좌"),
                                        ("memory_status", "기억"), ("reference_status", "문서")) if usage.get(key) == "unavailable"]
    notes = [f"⚠️ 읽지 못한 자료: {', '.join(missing)}"] if missing else []
    if not usage.get("reference_count"):
        notes.append("ℹ️ 붙은 자료 없이 한 답변입니다.")
    if message["provider"] == "mock":
        notes.append("ℹ️ AI 미연결: 시험용 답변입니다.")
    return "\n".join([f"[{name}]", message["content"], *([""] + notes if notes else [])])


def result(task: dict[str, Any], name: str) -> str:
    head = f"[회의 결과] {task['instruction']}" if task["kind"] == "meeting" else f"[{name} 업무 완료] {task['title']}"
    return f"{clip(head, 300)}\n\n{task['result'] or '내용 없음'}"


def results(tasks: list[dict[str, Any]], names: dict[str, str]) -> str:
    if not tasks:
        return "[최근 업무·회의]\n지시한 업무나 회의가 없습니다."
    rows = [
        f"{when(t['created_at'])} {'회의' if t['kind'] == 'meeting' else names.get(t['employee_id'], t['employee_id'])} · "
        f"{TASK_STATUSES.get(t['status'], t['status'])}\n{clip(t['instruction'], 100)}"
        + (f"\n→ {clip(t['result'] or t['error'], 300)}" if t["result"] or t["error"] else "")
        for t in tasks
    ]
    return "\n\n".join(["[최근 업무·회의]", *rows])


def money(value: str | Decimal, currency: str, signed: bool = False) -> str:
    amount = round(Decimal(value), 0 if currency == "KRW" else 2)
    sign = "-" if amount < 0 else "+" if signed and amount > 0 else ""
    return f"{sign}{abs(amount):,.0f}원" if currency == "KRW" else f"{sign}${abs(amount):,.2f}"


def percent(value: str | Decimal) -> str:
    number = round(Decimal(value) * 100, 2)
    return f"{number:+.2f}%" if number else "0.00%"


def when(value: str) -> str:
    return datetime.fromisoformat(value).astimezone(KST).strftime("%m-%d %H:%M")


WITHDRAW_USAGE = "예) /withdraw 50만 전 종목 규칙\n   /withdraw 0 전 종목 규칙 (해제)\n   /withdraw (지금 잡아 둔 금액 보기)"


def reserve_line(a: dict[str, Any]) -> str:
    """계좌의 출금 예정 금액과 준비 상태 한 줄."""
    shortfall = Decimal(a.get("reserve_shortfall") or 0)
    ready = "현금으로 준비됨" if shortfall <= 0 else f"현금 {money(shortfall, a['currency'])} 모자람(매도 진행 중)"
    note = f" · {clip(a['reserve_note'], 60)}" if a.get("reserve_note") else ""
    return f"{_name(a)}: {money(a['reserved_cash'], a['currency'])} ({ready}){note}"


def reserved(accounts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [a for a in accounts if Decimal(a.get("reserved_cash") or 0) > 0]


def reserves(accounts: list[dict[str, Any]]) -> str:
    kept = reserved(accounts)
    if not kept:
        return f"[출금 예정]\n잡아 둔 금액이 없습니다.\n{WITHDRAW_USAGE}"
    return "\n".join(["[출금 예정] 이 금액은 매수에 쓰지 않습니다", *(f"• {reserve_line(a)}" for a in kept)])


AFTER_WITHDRAWAL = "실제 출금은 직접 하셔야 합니다. 출금한 뒤 \"출금했어\"라고 보내 주시면 계좌에서 뺍니다."


def deposit_result(result: dict[str, Any]) -> str:
    """입금 기록 결과."""
    a = result["account"]
    return (f"✅ {_name(a)}: {money(result['amount'], a['currency'])} 입금을 기록했습니다. 평가액 {money(a['equity'], a['currency'])}\n"
            "전략 계좌면 다음에 종목을 바꿀 때 이 돈까지 나눠 담습니다. 수익률은 입금의 영향을 빼고 계산합니다.")


def withdrawal_result(result: dict[str, Any]) -> str:
    """출금 기록 결과."""
    a = result["account"]
    text = f"✅ {_name(a)}: {money(result['amount'], a['currency'])} 출금을 기록했습니다. 남은 평가액 {money(a['equity'], a['currency'])}"
    if Decimal(a.get("reserved_cash") or 0) > 0:
        text += f"\n아직 잡아 둔 출금 예정 금액: {money(a['reserved_cash'], a['currency'])}"
    return text + "\n수익률은 출금의 영향을 빼고 계산합니다."


def reserve_result(result: dict[str, Any]) -> str:
    """출금 예정 금액을 정한 결과."""
    a, orders = result["account"], [o for o in result["orders"] if o["status"] != "rejected"]
    if Decimal(a["reserved_cash"]) <= 0:
        return f"{_name(a)}: 출금 예정 금액을 풀었습니다. 현금을 다시 매수에 쓸 수 있습니다."
    text = f"💰 {_name(a)}: 출금 예정 {money(a['reserved_cash'], a['currency'])}을 잡아 두었습니다. 이 금액은 매수에 쓰지 않습니다."
    shortfall = Decimal(a.get("reserve_shortfall") or 0)
    if shortfall <= 0:
        return text + f"\n현금 {money(a['cash'], a['currency'])}이 있어 바로 준비됐습니다.\n{AFTER_WITHDRAWAL}"
    text += f"\n현금이 {money(shortfall, a['currency'])} 모자랍니다."
    if orders:
        names = ", ".join(f"{o.get('name') or o['instrument_id']} {o['quantity']:,}주" for o in orders[:10])
        text += (f"\n보유 종목을 비중대로 조금씩 파는 가상 주문 {len(orders)}건을 냈습니다(다음 장 시가 체결): {clip(names, 400)}"
                 "\n준비되면 알려 드리겠습니다.")
    else:
        text += "\n이미 낸 매도의 체결을 기다리는 중이거나 지금 팔 수 있는 종목이 없습니다. 다음 시세가 들어오면 모자란 만큼 다시 팝니다."
    return f"{text}\n{AFTER_WITHDRAWAL}"


def held_names(accounts: list[dict[str, Any]]) -> dict[str, str]:
    """모의 계좌가 보유했거나 이번에 담기로 한 종목 ID → 이름."""
    names: dict[str, str] = {}
    for a in accounts:
        for item in [*a.get("positions", []), *(a.get("strategy_state") or {}).get("picked", [])]:
            names[item["instrument_id"]] = item.get("name") or item["instrument_id"]
    return names


def disclosure(item: dict[str, Any], names: dict[str, str]) -> str:
    """보유 종목에 나온 중요 공시 알림."""
    stocks = ", ".join(names[i] for i in item["instrument_ids"] if i in names)
    kind = CATEGORIES.get(item["category"], item["category"])
    return f"📢 보유 종목 공시 ({kind}): {stocks}\n{clip(item['title'], 200)}\n{item['url']}"


def data_name(row: dict[str, Any]) -> str:
    return f"{DATA_SOURCES.get(row['source'], row['source'])}({MARKETS.get(row['currency'], row['currency'])})"


def data_line(row: dict[str, Any]) -> str:
    """시세가 어디까지 들어왔는지 한 줄."""
    last = row["last_trade_date"] or "없음"
    if row["missing_sessions"] >= STALE_SESSIONS:
        return f"⚠️ {data_name(row)}: {last}까지, 거래일 {row['missing_sessions']}일 밀림"
    return f"{data_name(row)}: {last}까지"


def status(system: dict[str, Any], execution: dict[str, Any], data: list[dict[str, Any]] | None = None,
           schedules: list[dict[str, Any]] | None = None) -> str:
    lines = ["[시스템 상태]"]
    lines += [f"{'✅' if ok else '❌'} {SERVICES.get(name, name)}" for name, ok in system["services"].items()]
    if system["services"].get("core"):
        tasks = system["tasks"]
        lines.append(f"업무: 대기 {tasks.get('queued', 0)}, 진행 {tasks.get('running', 0)}, 실패 {tasks.get('failed', 0)}")
    if system["ai_provider"] == "mock":
        lines.append("AI: 미연결 (답변과 판단은 시험용)")
    lines.append(f"실제 주문: {'켜짐' if system['live_trading'] else '꺼짐'}")
    lines += [data_line(row) for row in data or []]
    if schedules is not None:
        on = sum(s["enabled"] for s in schedules)
        lines.append(f"자동 수집 일정: 켜짐 {on}개, 꺼짐 {len(schedules) - on}개" if on else "⚠️ 자동 수집 일정이 모두 꺼져 있습니다")
    if not execution["available"]:
        lines.append("모의 주문 서비스: 꺼짐")
    elif (execution["kill_switch"] or {}).get("engaged"):
        lines.append(f"🛑 긴급 정지 중: {clip(execution['kill_switch']['reason'], 200)}")
    return "\n".join(lines)


def _name(account: dict[str, Any]) -> str:
    return clip(account["name"], 60) + (" (합성 데이터)" if account["allow_synthetic"] else "")


def accounts(items: list[dict[str, Any]]) -> str:
    """원화와 달러는 합치지 않고 시장별로 나눈다."""
    lines = ["[모의투자] 가상 자금"]
    for currency, market in MARKETS.items():
        own = [a for a in items if a["currency"] == currency]
        lines += ["", market] + ([] if own else ["계좌 없음"])
        for a in own:
            profit = Decimal(a["equity"]) + Decimal(a.get("withdrawn") or 0) - Decimal(a["initial_cash"])
            held = f"  보유 {len(a['positions'])}종목" if a.get("positions") else ""
            lines += [f"• {_name(a)}", f"  {money(a['equity'], currency)}  {money(profit, currency, True)} ({percent(a['return'])}){held}"]
            if Decimal(a.get("reserved_cash") or 0) > 0:
                lines.append(f"  출금 예정 {money(a['reserved_cash'], currency)}")
    return "\n".join(lines)


def rebalance(account: dict[str, Any]) -> str:
    """전 종목 규칙 계좌가 종목을 바꿨을 때의 알림. 주문은 다음 장 시가에 체결된다."""
    state = account["strategy_state"]
    picked = [p.get("name") or p["instrument_id"] for p in state.get("picked", [])]
    labels, counts = state.get("labels", {}), state.get("avoided", {})
    avoided = ", ".join(f"{labels.get(key, key)} {n}" for key, n in counts.items() if n)
    text = f"🔁 {_name(account)}: {state['trade_date']} 시세로 종목을 다시 골랐습니다 (가상 주문, 다음 장 시가 체결)."
    if state.get("resting"):
        text += "\n시장이 하락 추세라 이번 달은 새로 담지 않고 현금으로 쉽니다."
    else:
        text += f"\n담을 종목 {len(picked)}개: {clip(', '.join(picked), 300)}" if picked else "\n담을 종목이 없습니다."
    if state.get("excluded"):
        text += f"\n피한 종목 {len(state['excluded'])}개" + (f" ({avoided})" if avoided else "")
    if state.get("unaffordable"):
        text += f"\n한 주 값이 배정 금액보다 커서 건너뛴 종목 {state['unaffordable']}개"
    return text


def holdings(items: list[dict[str, Any]]) -> str:
    """계좌별 보유 종목(평가 손익 순서 없이 평가액이 큰 것부터)과 전 종목 규칙 계좌의 선정 기록."""
    lines = ["[보유 종목] 가상 자금"]
    for a in items:
        held = sorted(a.get("positions", []), key=lambda p: Decimal(p["market_value"]), reverse=True)
        state = a.get("strategy_state") or {}
        if not held and not state.get("trade_date"):
            continue
        lines += ["", f"• {_name(a)}"] + [
            f"  {p.get('name') or p['instrument_id']} {p['quantity']:,}주 {money(p['unrealized_pnl'], a['currency'], True)}"
            for p in held[:20]]
        if len(held) > 20:
            lines.append(f"  외 {len(held) - 20}종목")
        if state.get("trade_date"):
            labels = state.get("labels", {})
            skipped = [f"{e.get('name') or e['instrument_id']}({'·'.join(labels.get(r, r) for r in e['reasons'])})"
                       for e in state.get("excluded", [])[:10]]
            lines.append(f"  {state['trade_date']} 선정: 피한 종목 {len(state.get('excluded', []))}개"
                         + (f" - {', '.join(skipped)}" if skipped else ""))
    return "\n".join(lines) if len(lines) > 1 else "[보유 종목]\n보유한 종목이 없습니다."


def decision_line(d: dict[str, Any]) -> str:
    quantity = f" {d['quantity']:,}주" if d["quantity"] else ""
    synthetic = " (합성 데이터)" if ((d["context_snapshot"] or {}).get("data") or {}).get("synthetic") else ""
    name = ((d.get("context_snapshot") or {}).get("data") or {}).get("name") or d["instrument_id"]
    return f"{name} {ACTIONS.get(d['action'], d['action'])}{quantity} · {STATUSES.get(d['status'], d['status'])}{synthetic}"


def decisions(items: list[dict[str, Any]]) -> str:
    # 과거 재생에서 나온 판단은 지금의 판단으로 오해할 수 있어 뺀다
    live = [d for d in items if d["as_of"] is None][:5]
    if not live:
        return "[최근 투자 판단]\n투자 판단이 없습니다."
    return "\n\n".join(["[최근 투자 판단]"] + [f"{when(d['created_at'])} {decision_line(d)}\n{clip(d['rationale'], 200)}" for d in live])


def report(day: datetime, histories: list[tuple[dict[str, Any], list[dict[str, Any]]]], items: list[dict[str, Any]]) -> str:
    """하루 요약. 계좌별 마지막 평가 기록과 그 직전 기록의 차이를 기록 날짜와 함께 보여준다."""
    today = day.astimezone(KST).date()
    lines = [f"[{today:%Y-%m-%d} 요약]", "모의투자 (가상 자금)"]
    for currency, market in MARKETS.items():
        for account, points in histories:
            if account["currency"] != currency:
                continue
            line = f"• {market} {_name(account)}: 누적 {percent(account['return'])}"
            if len(points) > 1:
                last, before = (Decimal(p["equity"]) + Decimal(p.get("withdrawn") or 0) for p in (points[-1], points[-2]))
                change = last - before
                line += f", {points[-1]['date'][5:]} 기록 {money(change, currency, True)}"
            if points and points[-1].get("market_excess_return") is not None:
                line += f", 시장 대비 {percent(points[-1]['market_excess_return'])}p"
            lines.append(line)
    if not histories:
        lines.append("계좌 없음")
    if kept := reserved([account for account, _ in histories]):
        lines += ["", "출금 예정 (매수에 쓰지 않는 금액)", *(f"• {reserve_line(a)}" for a in kept)]
    made = [d for d in items if d["as_of"] is None and datetime.fromisoformat(d["created_at"]).astimezone(KST).date() == today]
    lines += ["", f"오늘 투자 판단 {len(made)}건"] + [f"• {decision_line(d)}" for d in made[:5]]
    return "\n".join(lines)
