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
    backtest,
    clip,
    data_line,
    data_name,
    decision_line,
    disclosure,
    held_names,
    quality,
    rebalance,
    day_state,
    issue_buy,
    issue_sold,
    playbook,
    playbook_key,
    day_trade_halt,
    day_trade_result,
    reserve_line,
    reserved,
    study,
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
    "studies": ("/market/pattern-studies", {"limit": 5}),
    "playbooks": ("/market/issue-playbooks", {"limit": 1}),
    "quality": ("/market/data-quality", {}),
    "backtests": ("/market/jobs", {"kind": "pick_backtest", "status": "succeeded", "limit": 3}),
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


# 하루에 몇 번만 바뀌고 읽는 데 품이 드는 것: 매번 읽지 않는다
SLOW = frozenset({"data", "quality", "studies", "playbooks", "backtests"})


async def collect(reader: CoreReader, slow: bool = True) -> dict[str, Any]:
    """읽은 것만 담는다. 실패했거나 이번에 읽지 않은 조회는 빠지고 그 항목의 상태는 그대로 유지된다."""
    snapshot = {}
    for name, (path, params) in SOURCES.items():
        if name in SLOW and not slow:
            continue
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
    if "accounts" in snapshot:
        # 단타 계좌: 손실 한도로 멈췄을 때 한 번, 장이 끝나고 거래가 있었으면 한 번
        traders = [(a, state) for a in snapshot["accounts"] if (state := day_state(a))]
        result["day_trade"] = {f"{a['id']}:{s['day']}:{s['halted']}": day_trade_halt(a) for a, s in traders
                               if s.get("halted") in ("daily_loss", "monthly_loss")}
        result["day_trade"] |= {f"{a['id']}:{s['day']}:result": day_trade_result(a) for a, s in traders
                                if s.get("final") and s.get("trades")}
        mixed = [(a, (a.get("strategy_state") or {}).get("issue") or {}) for a in snapshot["accounts"] if a.get("strategy") == "mix"]
        result["issue_trade"] = {f"{a['id']}:{i}:{plan['ordered_at']}": issue_buy(a, i, plan)
                                 for a, state in mixed for i, plan in state.get("positions", {}).items()}
        result["issue_trade"] |= {f"{a['id']}:{t['instrument_id']}:{t['sold_on']}:sold": issue_sold(a, t)
                                  for a, state in mixed for t in state.get("closed", [])}
    if "news" in snapshot and "accounts" in snapshot:
        names, since = held_names(snapshot["accounts"]), datetime.now(timezone.utc) - NEWS_AGE
        result["news"] = {
            n["id"]: disclosure(n, names) for n in snapshot["news"]
            if n["kind"] == "disclosure" and n["category"] and names.keys() & set(n["instrument_ids"])
            and datetime.fromisoformat(n["available_at"]) >= since
        }
    if "quality" in snapshot:
        checked = snapshot["quality"]
        result["quality"] = {f"{i['code']}:{i['trade_date']}": quality(checked["source"], i) for i in checked["issues"]}
    if "backtests" in snapshot:
        result["backtests"] = {j["id"]: backtest(j) for j in snapshot["backtests"]
                               if j["kind"] == "pick_backtest" and j["status"] == "succeeded"}
    if "studies" in snapshot:
        result["studies"] = {s["id"]: study(s) for s in snapshot["studies"]}
    if "playbooks" in snapshot:
        result["playbooks"] = {playbook_key(p): playbook(p) for p in snapshot["playbooks"]}
    if "jobs" in snapshot:
        result["jobs"] = {j["id"]: f"⚠️ 수집·분석 실패: {j['kind']} ({clip(j['error'] or '이유 없음', 150)})"
                          for j in snapshot["jobs"] if j["status"] == "failed"}
    return result


def compare(state: State, snapshot: dict[str, Any], muted: frozenset[str] = frozenset()) -> tuple[list[str], State]:
    """새로 알릴 문장과 다음 상태. muted에 든 종류(control/service.py의 ALERTS)는 문장만 빼고 상태는 그대로 따라간다."""
    found: list[tuple[str, str]] = []  # (알림 종류, 문장)
    services = snapshot["system"]["services"] if "system" in snapshot else {"core": False}
    failures = dict(state.failures)
    for name, ok in services.items():
        before = failures.get(name, 0)
        failures[name] = 0 if ok else before + 1
        if failures[name] == DOWN_AFTER:
            found.append(("services", f"❌ {SERVICES.get(name, name)} 서비스가 응답하지 않습니다."))
        elif ok and before >= DOWN_AFTER:
            found.append(("services", f"✅ {SERVICES.get(name, name)} 서비스가 다시 정상입니다."))

    kill_switch, blocked = state.kill_switch, state.blocked
    execution = snapshot.get("execution")
    if execution and execution["available"]:
        switch = execution["kill_switch"] or {}
        kill_switch = bool(switch.get("engaged"))
        if kill_switch and not state.kill_switch:
            found.append(("safety", f"🛑 긴급 정지가 켜졌습니다: {clip(switch['reason'], 200)}"))
        elif state.kill_switch and not kill_switch:
            found.append(("safety", "✅ 긴급 정지가 풀렸습니다."))
        stopped = {a["id"]: a for a in execution["accounts"] if a["blocked_reason"]}
        found += [("safety", f"🛑 매수 차단: {clip(a['name'], 60)} ({clip(a['blocked_reason'], 200)})")
                  for key, a in stopped.items() if key not in state.blocked]
        blocked = frozenset(stopped)

    stale = state.stale
    if "data" in snapshot:
        late = {f"{r['source']}:{r['currency']}": r for r in snapshot["data"] if r["missing_sessions"] >= STALE_SESSIONS}
        found += [("stale", f"{data_line(r)}. 수집 일정과 컴퓨터가 켜져 있는지 확인하세요.") for key, r in late.items() if key not in stale]
        fresh = {f"{r['source']}:{r['currency']}": r for r in snapshot["data"] if r["missing_sessions"] < STALE_SESSIONS}
        found += [("stale", f"✅ {data_name(r)}가 다시 최신입니다 ({r['last_trade_date']}까지).")
                  for key, r in fresh.items() if key in stale]
        stale = frozenset(late)

    short = state.short
    if "accounts" in snapshot:
        # 모자랐던 현금이 모두 마련됐을 때 알린다. 처음부터 충분했으면 요청할 때 이미 답했다
        kept = {f"{a['id']}:{a['reserved_cash']}": a for a in reserved(snapshot["accounts"])}
        short = frozenset(key for key, a in kept.items() if Decimal(a.get("reserve_shortfall") or 0) > 0)
        found += [("reserve", f"💰 출금 준비 완료 - {reserve_line(a)}\n실제로 출금한 뒤 \"출금했어\"라고 보내 주세요.")
                  for key, a in kept.items() if key in state.short and key not in short]

    seen = dict(state.seen)
    for name, items in _events(snapshot).items():
        if name in seen:
            # 대응표 학습은 연구와 같은 알림 종류로 켜고 끈다
            found += [("studies" if name == "playbooks" else name, text) for key, text in items.items() if key not in seen[name]]
        seen[name] = frozenset(items)
    lines = [text for kind, text in found if kind not in muted]
    if len(lines) > MAX_LINES:
        lines = lines[:MAX_LINES] + [f"외 {len(lines) - MAX_LINES}건"]
    return lines, State(failures, kill_switch, blocked, stale, seen, short)
