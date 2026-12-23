"""학습 루프 2단계 통합 테스트 (실제 PostgreSQL 필요, memory는 가짜): 후보 목록 대행, 승인 권한·dev 승격 금지·근거 필수, 거절, 검증 업무 생성."""

import asyncio
import uuid

import httpx

from frontier_core.clients.memory import MemoryClient
from frontier_core.db import _session_factory, get_engine
from frontier_core.main import app

STORE: dict[str, dict] = {}


def _fake_memory():
    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if request.method == "GET" and path == "/api/v1/memories":
            return httpx.Response(200, json=[m for m in STORE.values() if m["status"] == "candidate"])
        if request.method == "GET":
            memory = STORE.get(path.rsplit("/", 1)[-1])
            return httpx.Response(200, json=memory) if memory else httpx.Response(404, json={})
        if path.endswith("/verify"):
            import json

            memory = STORE[path.split("/")[-2]]
            memory["status"] = json.loads(request.content)["status"]
            return httpx.Response(200, json=memory)
        if path.endswith("/candidates"):
            new_id = str(uuid.uuid4())
            return httpx.Response(201, json={"id": new_id})
        return httpx.Response(404)

    return MemoryClient("http://memory", transport=httpx.MockTransport(handler))


def _put(mode: str) -> str:
    memory_id = str(uuid.uuid4())
    STORE[memory_id] = {"id": memory_id, "status": "candidate", "mode": mode, "namespace": "employee:cio"}
    return memory_id


def test_candidates_list_and_decisions(client):
    app.state.memory_client = _fake_memory()
    general, dev = _put("general"), _put("dev")
    assert {m["id"] for m in client.get("/api/v1/learning/candidates").json()} >= {general, dev}
    url = "/api/v1/learning/candidates/{}/{}"
    body = {"actor": "risk-manager", "reason": "근거 확인", "evidence": [{"type": "url", "value": "x"}]}
    assert client.post(url.format(general, "approve"), json={**body, "actor": "market-analyst"}).status_code == 403
    assert client.post(url.format(general, "approve"), json={**body, "evidence": []}).status_code == 400
    assert client.post(url.format(dev, "approve"), json=body).status_code == 409
    assert client.post(url.format(general, "approve"), json=body).json()["status"] == "verified"
    assert client.post(url.format(general, "reject"), json=body).status_code == 409
    assert client.post(url.format(dev, "reject"), json={**body, "actor": "ceo"}).json()["status"] == "rejected"
    assert client.post(url.format(str(uuid.uuid4()), "reject"), json=body).status_code == 404


def test_publish_creates_review_task_for_non_dev(client, migrated_db):
    from sqlalchemy import text

    from frontier_core.academy.learning import publish_batch

    task_id = client.post("/api/v1/tasks", json={"employee_id": "cio", "title": "t", "instruction": "i"}).json()["id"]
    with migrated_db.begin() as conn:
        conn.execute(
            text("INSERT INTO memory_outbox (task_id, payload, idempotency_key, status) "
                 "VALUES (:t, CAST(:p AS jsonb), :k, 'pending')"),
            {"t": task_id, "k": f"task-result:{task_id}",
             "p": '{"namespace": "employee:cio", "kind": "episodic", "content": "c", "mode": "general", '
                  '"source": "core.task", "observed_at": "2026-12-22T00:00:00+00:00", "metadata": {}}'},
        )

    async def run():
        async with _session_factory()() as session:
            return await publish_batch(session, _fake_memory())

    get_engine.cache_clear()
    _session_factory.cache_clear()
    try:
        assert asyncio.run(run())["sent"] == 1
    finally:
        get_engine.cache_clear()
        _session_factory.cache_clear()
    reviews = client.get("/api/v1/tasks", params={"employee_id": "risk-manager"}).json()
    assert len(reviews) == 1 and reviews[0]["kind"] == "review"


def test_confirmed_patterns_become_candidates_once(client, migrated_db):
    from sqlalchemy import text

    from frontier_core.academy.learning import publish_batch
    from frontier_core.clients.analytics import AnalyticsClient

    study_id, period = str(uuid.uuid4()), {"events": 900, "blocks": 40, "mean": 0.012, "t": 5.0, "win_rate": 0.55}
    result = {"signal": "week_losers", "group": "all", "horizon": 5, "direction": "up", "probability": 0.0001, "net_return": 0.009,
              "discovery": period, "holdout": period, "statement": "규칙 문장"}
    study = {"id": study_id, "data_source": "data_go_kr", "synthetic": False, "created_at": "2026-12-23T00:00:00Z",
             "summary": {"start": "2020-01-02", "split_date": "2024-01-02", "end": "2026-12-22"},
             "results": [{**result, "status": "confirmed"}, {**result, "horizon": 20, "status": "refuted"}]}
    app.state.analytics_client = AnalyticsClient("http://analytics", transport=httpx.MockTransport(
        lambda r: httpx.Response(200, json=study) if r.url.path.endswith(study_id) else httpx.Response(404, json={})))
    url = "/api/v1/learning/pattern-studies/{}/memories"
    assert client.post(url.format(study_id)).json() == {"confirmed": 1, "queued": 1}
    assert client.post(url.format(study_id)).json() == {"confirmed": 1, "queued": 0}
    assert client.post(url.format(uuid.uuid4())).status_code == 404
    with migrated_db.connect() as conn:
        payload = conn.scalar(text("SELECT payload FROM memory_outbox"))
    assert (payload["namespace"], payload["mode"], payload["valid_until"][:10]) == ("shared", "replay", "2027-06-21")
    assert "규칙 문장" in payload["content"] and "900건" in payload["content"]

    async def run():
        async with _session_factory()() as session:
            return await publish_batch(session, _fake_memory())

    get_engine.cache_clear()
    _session_factory.cache_clear()
    try:
        assert asyncio.run(run())["sent"] == 1
    finally:
        get_engine.cache_clear()
        _session_factory.cache_clear()
    assert client.get("/api/v1/tasks", params={"employee_id": "risk-manager"}).json() == []  # AI 검증 업무는 만들지 않는다
