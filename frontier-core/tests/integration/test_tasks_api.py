"""업무 큐·이벤트 통합 테스트 (실제 PostgreSQL 필요): 업무 생성·멱등·중복 키·깊이 제한·취소, worker 실행·재시도·비용 한도, 이벤트 수신·중복 제거·업무 생성, 일정 활성화, 학습 후보 outbox 기록·전달.

worker 함수는 별도 이벤트 루프(asyncio.run)에서 실행하므로 전후로 비동기 엔진 캐시를 비운다.
"""

import asyncio
import uuid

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
