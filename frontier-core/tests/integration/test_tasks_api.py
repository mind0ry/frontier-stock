"""업무 큐·이벤트 통합 테스트 (실제 PostgreSQL 필요): 업무 생성·멱등·중복 키·깊이 제한·취소, worker 실행·재시도·비용 한도, 이벤트 수신·중복 제거·업무 생성, 일정 활성화, 학습 후보 outbox 기록·전달.

worker 함수는 별도 이벤트 루프(asyncio.run)에서 실행하므로 전후로 비동기 엔진 캐시를 비운다.
"""

import asyncio
import uuid
from datetime import datetime, timezone

import pytest

from frontier_core.db import _session_factory, get_engine


def _run(coro_factory):
    get_engine.cache_clear()
    _session_factory.cache_clear()
    try:
        return asyncio.run(coro_factory())
    finally:
        get_engine.cache_clear()
        _session_factory.cache_clear()


def _create(client, **extra):
    body = {"employee_id": "cio", "title": "테스트 업무", "instruction": "검토하라", **extra}
    return client.post("/api/v1/tasks", json=body)


def _event_body(**extra):
    body = {
        "event_id": str(uuid.uuid4()),
        "schema_version": "1",
        "source_service": "analytics",
        "type": "price_jump",
        "instrument_id": "XKRX:005930",
        "trade_date": "2026-12-21",
        "occurred_at": "2026-12-21T06:30:00Z",
        "available_at": "2026-12-21T07:00:00Z",
        "synthetic": False,
        "data_source": "test",
        "payload": {"return": "0.08"},
    }
    body.update(extra)
    return body


def test_create_idempotent_and_dedupe(client):
    key = str(uuid.uuid4())
    first = client.post(
        "/api/v1/tasks", json={"employee_id": "cio", "title": "t", "instruction": "i"}, headers={"Idempotency-Key": key}
    )
    again = client.post(
        "/api/v1/tasks", json={"employee_id": "cio", "title": "t", "instruction": "i"}, headers={"Idempotency-Key": key}
    )
    assert (first.status_code, again.status_code) == (201, 200)
    assert first.json()["id"] == again.json()["id"]
    assert client.post(
        "/api/v1/tasks", json={"employee_id": "cio", "title": "다름", "instruction": "i"}, headers={"Idempotency-Key": key}
    ).status_code == 409
    a = _create(client, dedupe_key="same").json()
    b = _create(client, dedupe_key="same").json()
    assert a["id"] == b["id"]
    assert _create(client, employee_id="nobody").status_code == 404


def test_depth_limit_and_cancel(client):
    parent = _create(client).json()["id"]
    for _ in range(3):
        parent = _create(client, parent_id=parent).json()["id"]
    assert _create(client, parent_id=parent).status_code == 409
    task_id = _create(client).json()["id"]
    assert client.post(f"/api/v1/tasks/{task_id}/cancel").json()["status"] == "cancelled"
    assert client.post(f"/api/v1/tasks/{task_id}/cancel").status_code == 409


def test_worker_executes_and_enforces_token_limit(client):
    from frontier_core.worker import run_once

    ok_id = _create(client, priority=9).json()["id"]
    limited_id = _create(client, priority=1, token_limit=100, instruction="길게 " * 500).json()["id"]
    assert _run(lambda: run_once("test-worker")) is True
    assert _run(lambda: run_once("test-worker")) is True
    assert _run(lambda: run_once("test-worker")) is False
    ok = client.get(f"/api/v1/tasks/{ok_id}").json()
    assert ok["status"] == "succeeded" and ok["result"].startswith("[모의 응답]") and ok["attempts"] == 1
    limited = client.get(f"/api/v1/tasks/{limited_id}").json()
    assert limited["status"] == "failed" and "token limit" in limited["error"]


def test_event_creates_single_task(client):
    body = _event_body()
    first = client.post("/api/v1/events", json=body)
    again = client.post("/api/v1/events", json=body)
    assert (first.status_code, again.status_code) == (202, 200)
    assert first.json()["disposition"] == "task_created" and again.json()["duplicate"] is True
    task = client.get(f"/api/v1/tasks/{first.json()['task_id']}").json()
    assert task["employee_id"] == "market-analyst" and task["origin"] == "event"
    assert len(client.get("/api/v1/tasks?employee_id=market-analyst").json()) == 1


def test_schedule_enable(client):
    schedules = client.get("/api/v1/schedules").json()
    assert schedules[0]["id"] == "daily-market-review" and schedules[0]["enabled"] is False
    enabled = client.patch("/api/v1/schedules/daily-market-review", json={"enabled": True}).json()
    assert enabled["enabled"] is True and enabled["next_run_at"] is not None
    disabled = client.patch("/api/v1/schedules/daily-market-review", json={"enabled": False}).json()
    assert disabled["next_run_at"] is None


def test_success_enqueues_learning_candidate_and_publishes(client):
    import httpx

    from frontier_core.clients.memory import MemoryClient
    from frontier_core.worker import run_once

    task_id = _create(client).json()["id"]
    assert _run(lambda: run_once("test-worker")) is True
    assert client.get("/api/v1/learning/outbox/stats").json()["pending"] == 1
    received = []

    def memory(request: httpx.Request) -> httpx.Response:
        received.append(request.headers.get("idempotency-key"))
        return httpx.Response(201, json={"id": str(uuid.uuid4())})

    async def publish():
        client_ = MemoryClient("http://memory", transport=httpx.MockTransport(memory))
        try:
            return await run_once("test-worker", client_)
        finally:
            await client_.aclose()

    _run(publish)
    assert received == [f"task-result:{task_id}"]
    assert client.get("/api/v1/learning/outbox/stats").json()["sent"] == 1


def test_replay_event_creates_replay_task(client):
    body = _event_body(mode="replay", replay_run_id=str(uuid.uuid4()), as_of="2025-03-03T07:00:00Z")
    receipt = client.post("/api/v1/events", json=body).json()
    task = client.get(f"/api/v1/tasks/{receipt['task_id']}").json()
    assert task["run_mode"] == "replay" and task["as_of"].startswith("2025-03-03T07:00:00")
    assert task["title"].startswith("[REPLAY]")


def _sql(engine, statement):
    from sqlalchemy import text

    with engine.begin() as conn:
        conn.execute(text(statement))


EXPIRE = "UPDATE tasks SET lease_expires_at = clock_timestamp() - interval '1 second' WHERE status = 'running'"


@pytest.mark.parametrize("late_failure", [False, True])
def test_expired_attempt_cannot_overwrite_new_lease(client, migrated_db, late_failure):
    """재시작한 worker는 이름이 같을 수 있다. 이전 시도의 완료·실패 저장은 새 시도를 건드리지 않아야 한다."""
    from frontier_core.tasks import service

    task_id = _create(client).json()["id"]
    side_effects = []

    async def scenario():
        async with _session_factory()() as old, _session_factory()() as new:
            stale = await service.claim_next(old, "same-worker")
            assert await service.claim_next(new, "same-worker") is None  # 임대 중에는 가져가지 못한다
            _sql(migrated_db, EXPIRE)
            current = await service.claim_next(new, "same-worker")
            assert (current.id, stale.attempts, current.attempts) == (stale.id, 1, 2)
            if late_failure:
                assert await service.fail_or_retry(old, stale, "늦은 오류", final=True) is None
            else:
                assert await service.complete_task(old, stale, "늦은 결과", {}, 10, side_effects.append) is None
            done = await service.complete_task(new, current, "새 결과", {}, 10, side_effects.append)
            assert done.status == "succeeded"

    _run(scenario)
    task = client.get(f"/api/v1/tasks/{task_id}").json()
    assert (task["status"], task["result"], task["attempts"], task["tokens_used"]) == ("succeeded", "새 결과", 2, 10)
    assert len(side_effects) == 1


def test_expired_lease_is_discarded_before_takeover_and_reaped(client, migrated_db):
    """다른 worker가 이어받기 전이라도 만료된 임대로는 저장할 수 없고, 시도를 다 쓴 업무는 failed·취소 요청은 cancelled로 끝난다."""
    from frontier_core.tasks import service

    exhausted = _create(client, priority=9, max_attempts=1).json()["id"]
    cancelled = _create(client, priority=1).json()["id"]

    async def scenario():
        async with _session_factory()() as session:
            task = await service.claim_next(session, "w")
            _sql(migrated_db, EXPIRE)
            assert await service.complete_task(session, task, "늦은 결과", {}, 10) is None
        async with _session_factory()() as session:
            assert str((await service.claim_next(session, "w")).id) == cancelled
        assert client.post(f"/api/v1/tasks/{cancelled}/cancel").json()["cancel_requested"] is True
        _sql(migrated_db, EXPIRE)
        async with _session_factory()() as session:
            assert await service.claim_next(session, "w") is None

    _run(scenario)
    task = client.get(f"/api/v1/tasks/{exhausted}").json()
    assert (task["status"], task["error"], task["result"]) == ("failed", "lease expired after max attempts", None)
    assert client.get(f"/api/v1/tasks/{cancelled}").json()["status"] == "cancelled"


@pytest.mark.parametrize(("answer", "created"), [(True, 1), (False, 0), (None, 1)])
def test_schedule_with_calendar_skips_holidays(client, migrated_db, answer, created):
    """휴장일이면 건너뛰고, analytics가 응답하지 않으면(None) 업무를 빠뜨리지 않고 만든다."""
    from datetime import date

    from frontier_core.clients.analytics import AnalyticsClientError
    from frontier_core.tasks import service

    url = "/api/v1/schedules/daily-market-review"
    assert client.patch(url, json={"calendar": "XNYS"}).status_code == 400  # 시간대가 다르다
    assert client.patch(url, json={"calendar": None}).json()["calendar"] is None
    assert client.patch(url, json={"enabled": True, "calendar": "XKRX"}).json()["calendar"] == "XKRX"
    assert client.patch(url, json={"enabled": True}).json()["calendar"] == "XKRX"  # 생략하면 유지
    _sql(migrated_db, "UPDATE schedules SET next_run_at = '2026-12-25T07:30:00Z' WHERE id = 'daily-market-review'")
    asked = []

    async def is_session(calendar, day):
        asked.append((calendar, day))
        if answer is None:
            raise AnalyticsClientError("down")
        return answer

    async def scenario():
        async with _session_factory()() as session:
            return await service.run_due_schedules(session, datetime(2026, 12, 25, 7, 31, tzinfo=timezone.utc), is_session)

    try:
        assert _run(scenario) == created
        assert asked == [("XKRX", date(2026, 12, 25))]
        assert len(client.get("/api/v1/tasks").json()) == created
        after = next(s for s in client.get("/api/v1/schedules").json() if s["id"] == "daily-market-review")
        assert after["next_run_at"].startswith("2026-12-28T07:30:00")
    finally:
        client.patch(url, json={"enabled": False})
