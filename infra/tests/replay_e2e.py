"""실제 컨테이너에서 과거 재생 흐름을 확인한다: 재생 이벤트 → core 업무(가상 시각) → 판단·검토 → 재생 계좌 주문 → 시계 이동 → 체결 → 판단 반영·비교. 이어서 AI 답변의 자동 판단 → 복기 → 교훈 재확인, 규칙 전략 비교와 AI 포함 비교(worker 강제 종료 포함)도 확인한다.

최상위에서 `python infra/tests/replay_e2e.py`로 실행한다. `.env`와 기존 스택은 쓰지 않는다. 합성 데이터와 mock AI라 성과 수치에는 의미가 없다.
"""

import json
import os
import time
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

# 격리 프로젝트 이름을 따로 쓴다 (import 전에 정해야 한다)
os.environ["FRONTIER_TEST_PROJECT"] = "frontier-replay-e2e"
# 이 시험에는 memory 서비스가 없다
os.environ |= {"TEST_MEMORY_LEARNING": "false", "TEST_MEMORY_LIMIT": "0", "AI_MODEL_CUTOFFS": '{"mock-v1": "2024-01-01"}'}

from worker_recovery import ENV, PROJECT, SAMSUNG, SOURCE, api, check, compose, psql, rows, wait_for  # noqa: E402

SERVICES = ("core", "analytics")


def get(service: str, path: str, **params) -> dict | list:
    url = f"http://{compose('port', service, '8000')}/api/v1/{path}?{urlencode(params)}"
    with urlopen(Request(url, headers={"Authorization": f"Bearer {ENV[service.upper() + '_API_TOKEN']}"}), timeout=30) as response:
        return json.load(response)


def scenario() -> None:
    api("analytics", "ingestion/instruments", {"provider": "fixture"})
    api("analytics", "ingestion/daily-bars", {"provider": "fixture", "instrument_ids": [SAMSUNG],
                                            "start": "2024-01-01", "end": "2025-12-31"})
    # 수집 때 생긴 일반 이벤트는 이 시험의 대상이 아니므로 격리 DB에서 전달 대상에서 뺀다
    compose(*psql("frontier_analytics"), "-c", "DELETE FROM outbox_messages WHERE replay_run_id IS NULL")
    events = api("analytics", "replay/runs", {
        "instrument_ids": [SAMSUNG], "data_source": SOURCE, "start": "2025-01-01", "end": "2025-12-31"})["events_total"]
    compose("up", "-d", "--no-build", "--no-deps", "core-worker", "analytics-outbox")

    def replayed():
        found = rows("frontier_core", "SELECT id, status, run_mode, as_of FROM tasks ORDER BY as_of")
        return found if len(found) == events and all(t["status"] == "succeeded" for t in found) else None

    tasks = wait_for("재생 업무 완료", replayed)
    check(all(t["run_mode"] == "replay" and t["as_of"].startswith("2025-") for t in tasks), f"재생 업무 {len(tasks)}건이 가상 시각으로 실행됨")

    def account(name: str, **extra) -> str:
        return api("analytics", "paper/accounts", {"name": name, "currency": "KRW", "initial_cash": "100000000",
                                                   "allow_synthetic": True, "replay_start": "2025-01-01T00:00:00Z", **extra})["id"]

    ai = account("replay-ai", comparison_group="ai")
    quant = account("replay-quant", comparison_group="quant", strategy="buy_and_hold", instrument_ids=[SAMSUNG], data_source=SOURCE)

    def decide(task: dict) -> str:
        path = "decisions"
        decision = api("core", path, {"employee_id": "cio", "instrument_id": SAMSUNG, "action": "BUY", "quantity": 10,
                                      "rationale": "E2E", "evidence": [{"type": "note", "value": "E2E"}],
                                      "paper_account_id": ai, "task_id": task["id"]})
        snapshot = decision["context_snapshot"]["data"]
        check(snapshot["last_trade_date"] <= task["as_of"][:10], f"판단 자료가 가상 시각({task['as_of'][:10]}) 이전 것뿐임")
        api("core", f"{path}/{decision['id']}/review", {"reviewer_id": "risk-manager", "approve": True, "note": "E2E"})
        return decision["id"]

    first, last = decide(tasks[0]), decide(tasks[-1])
    submitted = api("core", f"decisions/{first}/execute", {})
    check(submitted["status"] == "submitted", "다음 장을 기다리는 주문으로 접수")
    started = time.monotonic()
    second = api("core", f"decisions/{last}/execute", {})
    took = time.monotonic() - started
    check(second["status"] == "submitted", f"나중 시각 주문이 시계를 약 1년 안에서 옮김 ({took:.1f}초)")
    done = api("core", f"decisions/{first}/execute", {})
    order = done["execution"]
    check(done["status"] == "executed" and order["price_date"] > tasks[0]["as_of"][:10], "첫 주문은 가상 시각 다음 장에 체결됨")
    bar = rows("frontier_analytics", f"SELECT open FROM daily_bars WHERE trade_date = '{order['price_date']}' AND source = '{SOURCE}'")[0]
    check(abs(float(order["fill_price"]) / float(bar["open"]) - 1.0005) < 1e-6, "체결가가 그날 시가 + 슬리피지와 같음")

    try:
        api("analytics", "paper/orders", {"account_id": ai, "instrument_id": SAMSUNG, "side": "buy", "quantity": 1,
                                          "fill_timing": "next_open", "as_of": "2025-01-02T10:00:00Z"})
        raise AssertionError("지나간 장의 주문이 접수됨")
    except HTTPError as error:
        check(error.code == 409, "이미 지나간 장의 주문은 거절")

    for account_id in (ai, quant):
        started = time.monotonic()
        api("analytics", f"paper/accounts/{account_id}/advance", {"to": "2026-01-15T12:00:00Z"})
        print(f"  시계 이동 {time.monotonic() - started:.1f}초", flush=True)
    check(api("core", f"decisions/{last}/execute", {})["status"] in ("executed", "submitted"), "마지막 주문 상태 확인")
    result = get("core", "market/paper-comparison", replay="true", include_synthetic="true")
    groups = {a["comparison_group"]: a for a in result["accounts"]}
    check(set(groups) == {"ai", "quant"} and result["days"] > 200, f"같은 {result['days']}일 구간으로 두 계좌 비교")
    check(groups["ai"]["ai_usage"]["tasks"] == 2 and groups["ai"]["ai_usage"]["tokens"] > 0 and groups["quant"]["ai_usage"]["tokens"] == 0,
          "AI 계좌에만 토큰 사용량이 집계됨")
    check(get("analytics", "paper/accounts") == [], "일반 모의 계좌 목록에는 재생 계좌가 없음")
    evaluated = api("core", "evaluations/run", {})
    check(evaluated["evaluated"] >= 2, f"재생 판단을 바로 사후 평가 ({evaluated['evaluated']}건)")
    check(get("core", "evaluations/summary", include_synthetic="true")["employees"] == [], "실시간 판단 집계에는 섞이지 않음")
    automatic(account("replay-auto", comparison_group="quant_ai"), events)
    compare_rules()
    compare_with_ai()


def compare_with_ai() -> None:
    """한 요청으로 지수·정량·AI·정량+AI를 비교한다. 도중에 core worker를 강제로 끝내도 이어서 끝난다."""
    benchmark = "XKRX:069500"
    has_index = bool(rows("frontier_analytics", f"SELECT 1 AS n FROM instruments WHERE instrument_id = '{benchmark}'"))
    if has_index:
        api("analytics", "ingestion/daily-bars", {"provider": "fixture", "instrument_ids": [benchmark],
                                                "start": "2025-01-01", "end": "2025-12-31"})
    before = rows("frontier_core", "SELECT count(*) AS n FROM decisions")[0]["n"]
    run = api("core", "replay-comparisons", {
        "currency": "KRW", "start": "2025-01-01", "end": "2025-12-30", "data_source": SOURCE, "initial_cash": "100000000",
        "instrument_ids": [SAMSUNG], "strategy": "momentum", "allow_synthetic": True, "max_events": 100})

    def state() -> dict:
        return get("core", f"replay-comparisons/{run['id']}")

    wait_for("재생 비교의 첫 판단들", lambda: (s := state())["next_event"] >= 2 or s["status"] in ("failed", "succeeded"))
    compose("kill", "core-worker")
    # 처리 중이던 업무의 임대가 끝나기를 기다리지 않도록 만료시킨다
    compose(*psql("frontier_core"), "-c", "UPDATE tasks SET lease_expires_at = now() WHERE status = 'running'")
    compose("up", "-d", "--no-build", "--no-deps", "core-worker")
    done = wait_for("재생 비교 완료", lambda: s if (s := state())["status"] in ("failed", "succeeded") else None, timeout=180)
    check(done["status"] == "succeeded" and done["next_event"] == done["events_total"] > 2,
          f"강제 종료 뒤에도 이벤트 {done['events_total']}건을 모두 처리 ({done['error']})")
    check(done["result"]["failures"] == {"analysis": 0, "decision": 0, "order": 0}, f"실패 없음 {done['result']['failures']}")
    compared = done["result"]["comparison"]
    by_id = {a["account_id"]: a for a in compared["accounts"]}
    accounts = {role: by_id[i] for role, i in done["accounts"].items() if i}
    check(set(accounts) == {"quant", "ai", "quant_ai"} | ({"index"} if has_index else set()) and compared["days"] > 200,
          f"{len(accounts)}개 계좌를 같은 {compared['days']}일로 비교")
    check(all(accounts[r]["ai_usage"]["decisions"] == done["events_total"] for r in ("ai", "quant_ai"))
          and accounts["quant"]["ai_usage"]["decisions"] == 0, "두 AI 계좌가 모든 이벤트를 한 번씩 판단")
    check({a["start_equity"] for a in accounts.values()} == {"100000000"}, "같은 초기 자본")
    after = rows("frontier_core", "SELECT count(*) AS n FROM decisions")[0]["n"]
    check(after - before == 2 * done["events_total"], "먼저 연결해 둔 다른 재생 계좌는 이 이벤트를 판단하지 않음")
    clocks = rows("frontier_analytics", f"SELECT DISTINCT replay_clock FROM paper_accounts WHERE name LIKE 'replay:{run['id']}:%'")
    check(len(clocks) == 1, "모든 계좌의 가상 시계가 같은 종료 시각에 있음")


def compare_rules() -> None:
    compose("up", "-d", "--no-build", "--no-deps", "analytics-worker")
    job = api("analytics", "replay/strategy-comparisons", {
        "currency": "KRW", "start": "2025-01-01", "end": "2025-03-31", "data_source": SOURCE,
        "initial_cash": "100000000", "allow_synthetic": True, "instrument_ids": [SAMSUNG],
        "strategies": [{"name": "기준", "strategy": "buy_and_hold"}, {"name": "모멘텀", "strategy": "momentum"},
                       {"name": "평균회귀", "strategy": "mean_reversion"}],
    })

    def completed():
        result = get("analytics", f"jobs/{job['id']}")
        return result if result["status"] in ("succeeded", "failed") else None

    saved = wait_for("규칙 전략 비교", completed)
    check(saved["status"] == "succeeded", f"비교 작업 성공 ({saved['error']})")
    comparison = saved["result"]["comparison"]
    check(saved["result"]["synthetic"] and comparison["days"] >= 60, "같은 과거 구간의 합성 시세 비교")
    check({account["strategy"] for account in comparison["accounts"]} == {"buy_and_hold", "momentum", "mean_reversion"}
          and {account["start_equity"] for account in comparison["accounts"]} == {"100000000"},
          "한 요청에서 만든 세 계좌의 전략과 공통 초기 자본 확인")


def automatic(account_id: str, events: int) -> None:
    """이벤트 분석이 사람 손 없이 판단·주문으로 이어지고, 결과가 나온 판단은 복기와 교훈 재확인으로 이어진다."""
    route = Request(f"http://{compose('port', 'core', '8000')}/api/v1/decisions/routes/{account_id}", method="PUT",
                    data=json.dumps({"auto_execute": True}).encode(),
                    headers={"Authorization": f"Bearer {ENV['CORE_API_TOKEN']}", "Content-Type": "application/json"})
    with urlopen(route, timeout=30) as response:
        check(json.load(response)["run_mode"] == "replay", "재생 계좌를 이벤트 분석에 연결")
    api("analytics", "replay/runs", {"instrument_ids": [SAMSUNG], "data_source": SOURCE, "start": "2025-01-01", "end": "2025-12-31"})
    query = f"SELECT status, error, as_of FROM tasks WHERE kind = 'decision' AND params->>'paper_account_id' = '{account_id}' ORDER BY created_at"

    def decided():
        found = rows("frontier_core", query)
        return found if len(found) == events and all(t["status"] in ("succeeded", "failed") for t in found) else None

    tasks = wait_for("자동 판단 완료", decided)
    check(all(t["status"] == "succeeded" for t in tasks), f"판단 업무 {len(tasks)}건 성공 {[t['error'] for t in tasks if t['error']]}")
    check([t["as_of"] for t in tasks] == sorted(t["as_of"] for t in tasks), "가상 시각 순서대로 판단")
    decisions = rows("frontier_core", "SELECT status, action, knowledge, reviewer_id, execution FROM decisions "
                                      f"WHERE paper_account_id = '{account_id}'")
    orders = get("analytics", f"paper/accounts/{account_id}/orders", limit=200)
    ordered = [d for d in decisions if d["action"] in ("BUY", "ADD", "SELL")]
    check(len(decisions) == events and len(orders) == len(ordered) > 0, f"판단 {len(decisions)}건 중 주문 {len(orders)}건 접수")
    check(any(o["status"] == "filled" for o in orders) and all(o["status"] != "rejected" for o in orders), "주문이 체결되고 거절된 것이 없음")
    check(all(d["knowledge"] == "after_cutoff" and d["reviewer_id"] is None for d in decisions), "학습 종료일 뒤의 판단으로 기록")

    api("core", "evaluations/run", {})

    def reviewed():
        lessons = get("core", "learning/lessons")
        return lessons if lessons and lessons[0]["examined"] >= 3 else None

    lessons = wait_for("복기와 교훈 재확인", reviewed)
    check(len(lessons) == 1, f"같은 교훈은 한 번만 시험 (사례 {lessons[0]['examined']}건 확인)")
    early = rows("frontier_core", "SELECT count(*) AS n FROM lesson_checks c JOIN decisions d ON d.id = c.decision_id "
                                  "JOIN lessons l ON l.id = c.lesson_id WHERE d.as_of < l.learned_until")
    check(early[0]["n"] == 0, "교훈을 배운 기간의 판단은 재확인에 쓰지 않음")


def main() -> None:
    if compose("ps", "--all", "--quiet"):
        raise SystemExit(f"{PROJECT} 프로젝트의 컨테이너가 이미 있습니다. 다른 실행이 끝났는지 확인하세요.")
    try:
        compose("build", "postgres", *SERVICES)
        started = time.monotonic()
        compose("up", "-d", "--no-build", "--wait", *SERVICES)
        scenario()
        print(f"통과 ({time.monotonic() - started:.0f}초)")
    except BaseException:
        try:
            print(compose("logs", "--tail", "40", "core", "analytics", "core-worker", "analytics-outbox"))
        except RuntimeError as error:
            print(error)
        raise
    finally:
        # DB가 tmpfs이므로 컨테이너·네트워크만 내리면 된다 (볼륨 삭제 옵션은 쓰지 않는다)
        compose("down", "--timeout", "5")


if __name__ == "__main__":
    main()
