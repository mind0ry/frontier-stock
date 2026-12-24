"""Telegram 알림 판정: 조회 결과를 직전 상태와 비교해 새로 생긴 일만 문장으로 만든다.

상태는 메모리에만 둔다. 처음 읽은 목록은 이미 본 것으로 치므로 봇이 꺼져 있던 동안의 실패·체결은 알리지 않는다.
긴급 정지, 계좌 차단, 서비스 중단은 지금 상태가 중요하므로 봇을 켤 때 이미 그런 상태여도 알린다.
"""

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

from frontier_core.telegram.messages import (
    SERVICES,
    STALE_SESSIONS,
    clip,
    data_line,
    data_name,
    decision_line,
    disclosure,
    held_names,
    rebalance,
    reserve_line,
    reserved,
)
from frontier_core.telegram.reader import CoreReader, CoreUnavailable

# 연속으로 이만큼 실패해야 중단으로 본다 (재시작 중의 짧은 끊김 제외)
DOWN_AFTER = 2
MAX_LINES = 10
SOURCES = {
    "system": ("/system", {}),
    "execution": ("/market/execution", {"limit": 1}),
    "decisions": ("/decisions", {"limit": 100}),
    "tasks": ("/tasks", {"status": "failed", "limit": 100}),
    "jobs": ("/market/jobs", {"limit": 100}),
    "accounts": ("/market/paper-accounts", {}),
    "data": ("/market/data-status", {}),
    "news": ("/market/news", {"limit": 100, "held": "true"}),
}
# 이보다 오래된 공시는 알리지 않는다 (종목을 새로 담았을 때 지난 공시가 몰려오지 않게)
NEWS_AGE = timedelta(hours=24)


@dataclass(frozen=True)
class State:
    failures: dict[str, int] = field(default_factory=dict)
    kill_switch: bool = False
    blocked: frozenset[str] = frozenset()
    # 시세가 밀린 출처 (켤 때 이미 밀려 있어도 알린다)
    stale: frozenset[str] = frozenset()
    # 목록 이름 → 이미 본 항목. 아직 한 번도 읽지 못한 목록은 없다
    seen: dict[str, frozenset[str]] = field(default_factory=dict)
    # 출금 예정 금액보다 현금이 모자란 계좌와 금액
    short: frozenset[str] = frozenset()


async def collect(reader: CoreReader) -> dict[str, Any]:
    """읽은 것만 담는다. 실패한 조회는 빠지고 그 항목의 상태는 그대로 유지된다."""
    snapshot = {}
    for name, (path, params) in SOURCES.items():
        try:
            snapshot[name] = await reader.get(path, **params)
        except CoreUnavailable:
            if name == "system":  # core가 멈췄으면 나머지도 읽을 수 없다
                break
    return snapshot


def _events(snapshot: dict[str, Any]) -> dict[str, dict[str, str]]:
    """목록별 {항목 키: 문장}. 과거 재생에서 나온 것은 뺀다."""
    result = {}
    if "decisions" in snapshot:
        result["decisions"] = {
            f"{d['id']}:{d['status']}": f"📌 투자 판단: {decision_line(d)}" for d in snapshot["decisions"]
            if d["as_of"] is None and d["status"] in ("proposed", "executed", "execution_failed")
        }
    if "tasks" in snapshot:
        result["tasks"] = {t["id"]: f"⚠️ 업무 실패: {clip(t['title'], 80)} ({clip(t['error'] or '이유 없음', 150)})"
                           for t in snapshot["tasks"] if t["run_mode"] != "replay"}
    if "accounts" in snapshot:
        # 전 종목 규칙 계좌가 종목을 바꾼 날마다 한 번
        result["accounts"] = {f"{a['id']}:{a['strategy_state']['trade_date']}": rebalance(a) for a in snapshot["accounts"]
                              if (a.get("strategy_state") or {}).get("trade_date")}
    if "news" in snapshot and "accounts" in snapshot:
        names, since = held_names(snapshot["accounts"]), datetime.now(timezone.utc) - NEWS_AGE
        result["news"] = {
            n["id"]: disclosure(n, names) for n in snapshot["news"]
            if n["kind"] == "disclosure" and n["category"] and names.keys() & set(n["instrument_ids"])
            and datetime.fromisoformat(n["available_at"]) >= since
        }
    if "jobs" in snapshot:
        result["jobs"] = {j["id"]: f"⚠️ 수집·분석 실패: {j['kind']} ({clip(j['error'] or '이유 없음', 150)})"
                          for j in snapshot["jobs"] if j["status"] == "failed"}
    return result


def compare(state: State, snapshot: dict[str, Any]) -> tuple[list[str], State]:
    lines: list[str] = []
    services = snapshot["system"]["services"] if "system" in snapshot else {"core": False}
    failures = dict(state.failures)
    for name, ok in services.items():
        before = failures.get(name, 0)
        failures[name] = 0 if ok else before + 1
        if failures[name] == DOWN_AFTER:
            lines.append(f"❌ {SERVICES.get(name, name)} 서비스가 응답하지 않습니다.")
        elif ok and before >= DOWN_AFTER:
            lines.append(f"✅ {SERVICES.get(name, name)} 서비스가 다시 정상입니다.")

    kill_switch, blocked = state.kill_switch, state.blocked
    execution = snapshot.get("execution")
    if execution and execution["available"]:
        switch = execution["kill_switch"] or {}
        kill_switch = bool(switch.get("engaged"))
        if kill_switch and not state.kill_switch:
            lines.append(f"🛑 긴급 정지가 켜졌습니다: {clip(switch['reason'], 200)}")
        elif state.kill_switch and not kill_switch:
            lines.append("✅ 긴급 정지가 풀렸습니다.")
        stopped = {a["id"]: a for a in execution["accounts"] if a["blocked_reason"]}
        lines += [f"🛑 매수 차단: {clip(a['name'], 60)} ({clip(a['blocked_reason'], 200)})"
                  for key, a in stopped.items() if key not in state.blocked]
        blocked = frozenset(stopped)

    stale = state.stale
    if "data" in snapshot:
        late = {f"{r['source']}:{r['currency']}": r for r in snapshot["data"] if r["missing_sessions"] >= STALE_SESSIONS}
        lines += [f"{data_line(r)}. 수집 일정과 컴퓨터가 켜져 있는지 확인하세요." for key, r in late.items() if key not in stale]
        fresh = {f"{r['source']}:{r['currency']}": r for r in snapshot["data"] if r["missing_sessions"] < STALE_SESSIONS}
        lines += [f"✅ {data_name(r)}가 다시 최신입니다 ({r['last_trade_date']}까지)." for key, r in fresh.items() if key in stale]
        stale = frozenset(late)

    short = state.short
    if "accounts" in snapshot:
        # 모자랐던 현금이 모두 마련됐을 때 알린다. 처음부터 충분했으면 요청할 때 이미 답했다
        kept = {f"{a['id']}:{a['reserved_cash']}": a for a in reserved(snapshot["accounts"])}
        short = frozenset(key for key, a in kept.items() if Decimal(a.get("reserve_shortfall") or 0) > 0)
        lines += [f"💰 출금 준비 완료 - {reserve_line(a)}\n실제로 출금한 뒤 \"출금했어\"라고 보내 주세요."
                  for key, a in kept.items() if key in state.short and key not in short]

    seen = dict(state.seen)
    for name, items in _events(snapshot).items():
        if name in seen:
            lines += [text for key, text in items.items() if key not in seen[name]]
        seen[name] = frozenset(items)
    if len(lines) > MAX_LINES:
        lines = lines[:MAX_LINES] + [f"외 {len(lines) - MAX_LINES}건"]
    return lines, State(failures, kill_switch, blocked, stale, seen, short)
