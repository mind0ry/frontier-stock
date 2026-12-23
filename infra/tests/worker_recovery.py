"""core·analytics worker를 처리 중에 SIGKILL로 끊고 임대 만료 뒤의 재실행과 최종 상태를 확인한다 (T18, T29).

최상위에서 `python infra/tests/worker_recovery.py`로 실행한다(Docker 필요, 이미지 준비 후 약 1분).
별도 Compose 프로젝트와 tmpfs DB, 임의 생성 비밀값을 쓰므로 `.env`와 기존 스택은 사용하지 않는다.
worker 코드는 바꾸지 않는다. 처리에 필요한 테이블을 잠가 "처리 중" 상태에 멈춰 두고 그때 강제 종료한다.
"""

import json
import os
import secrets
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[2]
# execution_e2e.py가 같은 도구를 다른 프로젝트 이름으로 쓴다
PROJECT = os.environ.get("FRONTIER_TEST_PROJECT", "frontier-recovery")
COMPOSE = ["docker", "compose", "--project-name", PROJECT, "--env-file", os.devnull,
           "-f", "compose.yaml", "-f", "infra/tests/compose.recovery.yaml"]
SECRET_KEYS = ("POSTGRES_PASSWORD", "CORE_DB_PASSWORD", "ANALYTICS_DB_PASSWORD", "MEMORY_DB_PASSWORD",
               "CORE_API_TOKEN", "ANALYTICS_API_TOKEN", "MEMORY_API_TOKEN",
               "EXECUTION_DB_PASSWORD", "EXECUTION_API_TOKEN")
ENV = {**os.environ, **{key: secrets.token_hex(24) for key in SECRET_KEYS}}
STARTED = time.monotonic()
SAMSUNG, SOURCE = "XKRX:005930", "fixture-synthetic"


def compose(*args: str) -> str:
    done = subprocess.run([*COMPOSE, *args], cwd=ROOT, env=ENV, capture_output=True, text=True, encoding="utf-8")
    if done.returncode:
        raise RuntimeError(f"compose {args[0]} 실패:\n{done.stderr[-3000:]}")
    return done.stdout.strip()


def psql(database: str) -> list[str]:
    return ["exec", "-T", "postgres", "psql", "-X", "-qAt", "-v", "ON_ERROR_STOP=1", "-U", "postgres", "-d", database]


def rows(database: str, query: str) -> list[dict]:
    """조회 결과를 JSON 행 목록으로 돌려준다."""
    return json.loads(compose(*psql(database), "-c", f"SELECT coalesce(json_agg(q), '[]') FROM ({query}) q"))


@contextmanager
def locked(database: str, tables: str, mode: str = "ACCESS EXCLUSIVE"):
    """테이블 잠금을 유지해 worker를 처리 중에 멈춘다. 블록을 나가면 잠금을 푼다. mode=EXCLUSIVE면 단순 조회는 막지 않는다."""
    process = subprocess.Popen([*COMPOSE, *psql(database)], cwd=ROOT, env=ENV, text=True, encoding="utf-8",
                               stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    try:
        process.stdin.write(f"BEGIN; LOCK TABLE {tables} IN {mode} MODE;\n\\echo locked\n")
        process.stdin.flush()
        if process.stdout.readline().strip() != "locked":
            raise RuntimeError(f"{tables} 잠금 실패")
        yield
    finally:
        process.communicate("ROLLBACK;\n", timeout=30)


def wait_for(description: str, probe, timeout: float = 90):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if value := probe():
            return value
        time.sleep(0.5)
    raise AssertionError(f"시간 초과: {description}")


def check(condition: bool, description: str) -> None:
    if not condition:
        raise AssertionError(description)
    print(f"[확인 {time.monotonic() - STARTED:4.0f}초] {description}", flush=True)


def api(service: str, path: str, body: dict) -> dict:
    address = compose("port", service, "8000")
    headers = {"Authorization": f"Bearer {ENV[service.upper() + '_API_TOKEN']}", "Content-Type": "application/json"}
    with urlopen(Request(f"http://{address}/api/v1/{path}", json.dumps(body).encode(), headers), timeout=60) as response:
        return json.load(response)


def crash_twice(worker: str, database: str, table: str, lock_tables: str, first: str, second: str) -> dict[str, dict]:
    """첫 업무와 둘째 업무를 각각 처리하던 중 worker를 강제 종료하고 다시 켠다. 반환: 종료 직후의 두 행."""
    def state():
        found = rows(database, f"SELECT id, status, attempts, lease_expires_at FROM {table} WHERE id IN ('{first}', '{second}')")
        return {row["id"]: row for row in found}

    def blocked(job_id: str):
        # 업무가 running이고 worker가 실제로 잠금을 기다리는 중인지 확인한다
        waiting = rows(database, "SELECT count(*) AS n FROM pg_stat_activity "
                       "WHERE wait_event_type = 'Lock' AND datname = current_database()")[0]["n"]
        return waiting and state()[job_id]["status"] == "running"

    with locked(database, lock_tables):
        for job_id in (first, second):
            compose("up", "-d", "--no-deps", worker)
            wait_for(f"{worker} 처리 중", lambda job_id=job_id: blocked(job_id))
            compose("kill", worker)
            # 죽은 worker의 DB 연결이 다음 확인에 섞이지 않게 정리한다 (서버는 잠금 대기 중 끊긴 연결을 모른다)
            compose(*psql(database), "-c", "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                    "WHERE wait_event_type = 'Lock' AND datname = current_database()")
        after = state()
    check(all(row["status"] == "running" and row["attempts"] == 1 for row in after.values()),
          f"{worker}: 강제 종료 직후 두 업무 모두 running, 시도 1회")
    compose("up", "-d", "--no-deps", worker)
    return after


def at(value: str) -> datetime:
    return datetime.fromisoformat(value)


def core_scenario() -> None:
    def create(priority: int, attempts: int) -> str:
        return api("core", "tasks", {"employee_id": "cio", "title": "복구 검증", "instruction": "검토하라", "timeout_seconds": 5,
                                     "priority": priority, "max_attempts": attempts})["id"]

    retried, exhausted = create(9, 3), create(1, 1)
    before = crash_twice("core-worker", "frontier_core", "tasks", "employees", retried, exhausted)

    def finished():
        found = {row["id"]: row for row in rows(
            "frontier_core", "SELECT id, status, attempts, error, finished_at, "
            "(SELECT count(*) FROM memory_outbox o WHERE o.task_id = t.id) AS outbox FROM tasks t")}
        return found if all(row["finished_at"] for row in found.values()) else None

    done = wait_for("core 업무 종료", finished)
    for task_id in (retried, exhausted):
        check(at(done[task_id]["finished_at"]) >= at(before[task_id]["lease_expires_at"]), "core: 임대 만료 전에는 손대지 않음")
    row = done[retried]
    check((row["status"], row["attempts"], row["outbox"]) == ("succeeded", 2, 1), "core: 재실행 성공, 시도 2회, 학습 후보 1건")
    row = done[exhausted]
    check((row["status"], row["attempts"], row["error"], row["outbox"]) == ("failed", 1, "lease expired after max attempts", 0),
          "core: 시도를 다 쓴 업무는 재실행 없이 failed")


def analytics_scenario() -> None:
    period = {"start": "2023-01-01", "end": "2025-12-31"}
    api("analytics", "ingestion/instruments", {"provider": "fixture"})
    api("analytics", "ingestion/daily-bars", {"provider": "fixture", "instrument_ids": [SAMSUNG], **period})
    walk = api("analytics", "jobs", {"kind": "walk_forward", "params": {
        "instrument_id": SAMSUNG, "strategy": "sma_cross", "data_source": SOURCE, **period,
        "param_grid": {"short_window": [10, 20], "long_window": [50, 100]}}})["id"]
    replay = api("analytics", "jobs", {"kind": "replay", "params": {
        "instrument_ids": [SAMSUNG], "data_source": SOURCE, **period}})["id"]
    events = rows("frontier_analytics", "SELECT count(*) AS n FROM market_events")[0]["n"]
    check(events > 0, f"analytics: 재생할 합성 이벤트 {events}건 준비")
    before = crash_twice("analytics-worker", "frontier_analytics", "analytics_jobs", "backtest_runs, replay_runs", walk, replay)

    def finished():
        found = {row["id"]: row for row in rows(
            "frontier_analytics", "SELECT id, status, attempts, error, result, started_at, finished_at FROM analytics_jobs")}
        return found if all(row["finished_at"] for row in found.values()) else None

    done = wait_for("analytics 작업 종료", finished)
    row = done[walk]
    check(at(row["started_at"]) >= at(before[walk]["lease_expires_at"]), "analytics: 임대 만료 뒤에 재실행 시작")
    runs = rows("frontier_analytics", "SELECT id FROM backtest_runs")
    check((row["status"], row["attempts"]) == ("succeeded", 2) and [r["id"] for r in runs] == [row["result"]["id"]],
          "analytics: walk_forward 재실행 성공, 시도 2회, 결과 1건")
    row = done[replay]
    counts = rows("frontier_analytics", "SELECT (SELECT count(*) FROM replay_runs) AS runs, "
                  "(SELECT count(*) FROM outbox_messages WHERE replay_run_id IS NOT NULL) AS messages")[0]
    check((row["status"], row["attempts"], counts) == ("failed", 1, {"runs": 0, "messages": 0}),
          "analytics: replay는 재실행 없이 failed, 재생 이벤트 발행 0건")


def main() -> None:
    if compose("ps", "--all", "--quiet"):
        raise SystemExit(f"{PROJECT} 프로젝트의 컨테이너가 이미 있습니다. 다른 실행이 끝났는지 확인하세요.")
    try:
        compose("build", "postgres", "core", "analytics")
        started = time.monotonic()
        compose("up", "-d", "--no-build", "--wait", "core", "analytics")
        with ThreadPoolExecutor(2) as pool:
            for future in [pool.submit(core_scenario), pool.submit(analytics_scenario)]:
                future.result()
        print(f"통과 ({time.monotonic() - started:.0f}초)")
    except BaseException:
        try:
            print(compose("logs", "--tail", "40", "core-worker", "analytics-worker"))
        except RuntimeError as error:
            print(error)
        raise
    finally:
        # DB가 tmpfs이므로 이 스크립트가 만든 컨테이너·네트워크만 내리면 된다 (볼륨 삭제 옵션은 쓰지 않는다)
        compose("down", "--timeout", "5")


if __name__ == "__main__":
    main()
