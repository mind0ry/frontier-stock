"""실제 컨테이너에서 모의 주문 전체 흐름을 확인한다: 합성 시세 조회 → 검증 → 전송 → 체결 → 대조, core 판단 연동, worker 강제 종료 복구, DB 백업·복원.

최상위에서 `python infra/tests/execution_e2e.py`로 실행한다. `.env`와 기존 스택은 쓰지 않는다.
"""

import json
import os
import shutil
import subprocess
import time
from datetime import date, timedelta
from urllib.request import Request, urlopen

# 격리 프로젝트 이름을 따로 써서 worker_recovery.py와 동시에 실행할 수 있다 (import 전에 정해야 한다)
os.environ["FRONTIER_TEST_PROJECT"] = "frontier-execution-e2e"

from worker_recovery import ENV, PROJECT, ROOT, SAMSUNG, api, check, compose, locked, psql, rows, wait_for  # noqa: E402

DB = "frontier_execution"


def call(method: str, path: str, body: dict | None = None, key: str | None = None) -> dict:
    headers = {"Authorization": f"Bearer {ENV['EXECUTION_API_TOKEN']}", "Content-Type": "application/json"}
    if key:
        headers["Idempotency-Key"] = key
    data = None if body is None else json.dumps(body).encode()
    url = f"http://{compose('port', 'execution', '8000')}/api/v1/{path}"
    with urlopen(Request(url, data, headers, method=method), timeout=30) as response:
        return json.load(response)


def script(name: str, *args: str) -> str:
    """운영 스크립트를 격리 프로젝트에 대해 실행한다."""
    env = {**ENV, "COMPOSE_PROJECT_NAME": PROJECT, "COMPOSE_ENV_FILES": os.devnull, "COMPOSE_PATH_SEPARATOR": ";",
           "COMPOSE_FILE": "compose.yaml;infra/tests/compose.recovery.yaml"}
    # Windows에서는 PATH의 bash가 WSL일 수 있어 Git Bash를 쓴다
    bash = os.environ.get("EXEPATH") and os.path.join(os.environ["EXEPATH"], "bash.exe")
    bash = bash if bash and os.path.isfile(bash) else shutil.which("bash")
    done = subprocess.run([bash, f"infra/scripts/{name}", *args], cwd=ROOT, env=env, capture_output=True, text=True, encoding="utf-8")
    if done.returncode:
        raise RuntimeError(f"{name} 실패:\n{done.stdout[-2000:]}{done.stderr[-2000:]}")
    return done.stdout


def scenario() -> None:
    today = date.today()
    api("analytics", "ingestion/instruments", {"provider": "fixture"})
    api("analytics", "ingestion/daily-bars", {"provider": "fixture", "instrument_ids": [SAMSUNG],
                                            "start": (today - timedelta(days=60)).isoformat(), "end": today.isoformat()})
    policy = call("POST", "risk-policies", {
        "currency": "KRW", "max_order_amount": "50000000", "max_position_amount": "50000000", "max_daily_loss": "1000000",
        "max_daily_buy_orders": 10, "max_quote_age_days": 10, "require_market_hours": False, "approved_by": "ceo", "note": "E2E",
        "max_volume_ratio": "0.5", "max_total_loss": "50000000"})
    account = call("POST", "accounts", {"name": "e2e", "mode": "broker_mock", "currency": "KRW", "initial_cash": "100000000",
                                        "allow_synthetic": True})["id"]

    def order(key: str, side: str = "buy", quantity: int = 10) -> dict:
        return call("POST", "order-intents", {"account_id": account, "instrument_id": SAMSUNG, "side": side, "quantity": quantity,
                                              "policy_version": policy["version"], "strategy_version": "e2e-v1"}, key)

    def finished(intent: dict):
        found = call("GET", f"order-intents/{intent['id']}")
        return found if found["finished_at"] else None

    def held() -> int:
        return sum(p["quantity"] for p in call("GET", f"accounts/{account}")["positions"])

    first = order("e2e-1")
    check(first["status"] == "accepted" and first["quote"]["synthetic"], "analytics의 합성 시세·거래량으로 검증 통과")
    check(float(first["quote"]["avg_volume"]) > 0, "주문 근거에 평균 거래량 기록")
    check(wait_for("첫 체결", lambda: finished(first))["status"] == "filled" and held() == 10, "worker가 전송하고 체결 10주 반영")
    check(order("e2e-1")["id"] == first["id"], "같은 키로 다시 보내면 기존 주문을 돌려줌")

    refused = call("POST", "order-intents", {"account_id": account, "instrument_id": SAMSUNG, "side": "buy", "quantity": 1,
                                             "limit_price": "20010", "policy_version": policy["version"],
                                             "strategy_version": "e2e-v1"}, "e2e-tick")
    check([v["code"] for v in refused["violations"]] == ["invalid_tick"], "호가 단위에 맞지 않는 지정가 거절")

    # 증권사 테이블의 쓰기만 잠가(대조용 조회는 통과) 전송 도중에 worker를 멈추고 강제 종료한다
    with locked(DB, "sim_accounts", "EXCLUSIVE"):
        second = order("e2e-2")
        wait_for("전송 중 상태", lambda: call("GET", f"order-intents/{second['id']}")["status"] == "submitting")
        compose("kill", "execution-worker")
        compose(*psql(DB), "-c", "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                "WHERE wait_event_type = 'Lock' AND datname = current_database()")
    compose("--profile", "execution", "up", "-d", "--no-deps", "execution-worker")
    done = wait_for("중단된 주문 정리", lambda: finished(second))
    check(done["status"] == "not_at_broker" and held() == 10, "전송 중 강제 종료: 다시 보내지 않고 not_at_broker로 종료")
    third = order("e2e-3", "sell", 4)
    check(wait_for("재시작 뒤 체결", lambda: finished(third))["status"] == "filled" and held() == 6, "재시작한 worker가 새 주문 처리")
    wait_for("계좌 대조", lambda: call("GET", f"accounts/{account}")["reconciled_at"])
    check(call("GET", f"accounts/{account}")["blocked_reason"] is None, "장부와 증권사 잔고 일치")

    decision = api("core", "decisions", {
        "employee_id": "cio", "instrument_id": SAMSUNG, "action": "BUY", "quantity": 1, "rationale": "E2E", "mode": "execution",
        "evidence": [{"type": "note", "value": "E2E"}], "execution_account_id": account})
    path = f"decisions/{decision['id']}"
    api("core", f"{path}/review", {"reviewer_id": "risk-manager", "approve": True, "note": "E2E"})
    # 체결 전에 core를 멈춰, 결과 이벤트가 core가 없는 동안 발생하게 한다
    compose("stop", "--timeout", "5", "execution-worker")
    submitted = api("core", f"{path}/execute", {})
    check(submitted["status"] == "submitted", "core 판단을 승인하고 주문 의도로 전송")
    compose("stop", "--timeout", "5", "core")
    compose("--profile", "execution", "up", "-d", "--no-deps", "execution-worker")
    pending = "SELECT status, attempts, payload->'payload'->>'order_id' AS order_id FROM event_outbox WHERE status <> 'sent'"
    waiting = wait_for("core 없이 전달 시도", lambda: next((e for e in rows(DB, pending) if e["attempts"] >= 2), None))
    check(waiting["status"] == "pending", "core가 멈춘 동안 체결 이벤트를 버리지 않고 다시 시도")
    compose("up", "-d", "--no-deps", "--no-build", "--wait", "core")

    def outcome():
        row = rows("frontier_core", f"SELECT status, execution FROM decisions WHERE id = '{decision['id']}'")[0]
        return row if row["status"] != "submitted" else None

    result = wait_for("판단 결과 이벤트", outcome)
    check(result["status"] == "executed" and result["execution"]["filled_quantity"] == 1 and held() == 7,
          f"core 재시작 뒤 체결 결과가 이벤트로 도착해 판단에 반영 (체결가 {result['execution']['fill_price']})")

    wait_for("이벤트 대기열 비움", lambda: not rows(DB, pending))
    received = rows("frontier_core", f"SELECT payload FROM inbound_events WHERE payload->>'order_id' = '{waiting['order_id']}'")
    check(len(received) == 1, "대기열이 비고 core에는 한 번만 기록")

    request = Request(f"http://{compose('port', 'core', '8000')}/api/v1/market/execution",
                      headers={"Authorization": f"Bearer {ENV['CORE_API_TOKEN']}"})
    with urlopen(request, timeout=30) as response:
        view = json.load(response)
    check(view["available"] and view["accounts"][0]["positions"][0]["quantity"] == 7 and len(view["orders"]) == 5,
          "core의 화면용 조회로 계좌·주문 표시")

    connect = "SELECT has_database_privilege('frontier_core', 'frontier_execution', 'CONNECT') AS c"
    check(rows(DB, connect)[0]["c"] is False, "core 계정은 execution DB에 접속할 수 없음")

    folder = script("backup.sh").split("backup written: ")[1].split()[0]
    saved = json.loads((ROOT / folder / "manifest.json").read_text(encoding="utf-8"))["databases"][DB]["row_counts"]
    check((saved["order_intents"], saved["fills"], saved["positions"]) == (5, 3, 1), "백업 기록의 행 수가 실제와 같음")
    try:
        order("e2e-after-backup")
        check(len(call("GET", "order-intents")) == 6, "백업 뒤 주문 1건 추가")
        check("모든 테이블 행 수 일치" in script("restore.sh", folder, "--yes"), "복원 뒤 행 수 대조 통과")
        # 기록과 다르면 실패로 알려야 한다
        manifest = ROOT / folder / "manifest.json"
        original = manifest.read_text(encoding="utf-8")
        manifest.write_text(original.replace('"order_intents": 5', '"order_intents": 7'), encoding="utf-8")
        try:
            script("restore.sh", folder, "--yes")
        except RuntimeError as error:
            check("MISMATCH frontier_execution.order_intents expected=7 actual=5" in str(error), "행 수가 다르면 복원 실패로 보고")
        else:
            raise AssertionError("행 수 불일치를 놓침")
        compose("--profile", "execution", "up", "-d", "--no-build", "--wait", "execution")
        check(len(call("GET", "order-intents")) == 5 and held() == 7, "백업 시점으로 복원")
    finally:
        # 이 실행이 만든 백업만 지운다
        shutil.rmtree(ROOT / folder)


def main() -> None:
    if compose("ps", "--all", "--quiet"):
        raise SystemExit(f"{PROJECT} 프로젝트의 컨테이너가 이미 있습니다. 다른 실행이 끝났는지 확인하세요.")
    try:
        compose("--profile", "execution", "build", "postgres", "core", "analytics", "execution")
        started = time.monotonic()
        compose("--profile", "execution", "up", "-d", "--no-build", "--wait", "core", "analytics", "execution")
        compose("--profile", "execution", "up", "-d", "--no-build", "--no-deps", "execution-worker", "execution-outbox")
        scenario()
        print(f"통과 ({time.monotonic() - started:.0f}초)")
    except BaseException:
        try:
            print(compose("--profile", "execution", "logs", "--tail", "40", "core", "execution", "execution-worker", "execution-outbox"))
        except RuntimeError as error:
            print(error)
        raise
    finally:
        # DB가 tmpfs이므로 컨테이너·네트워크만 내리면 된다 (볼륨 삭제 옵션은 쓰지 않는다)
        compose("--profile", "execution", "down", "--timeout", "5")


if __name__ == "__main__":
    main()
