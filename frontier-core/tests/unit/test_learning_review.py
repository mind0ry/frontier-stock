"""학습 루프 2단계 단위 테스트: 검증 업무 생성 형식, memory 클라이언트 목록·단건·상태 변경 요청 형식, 오류 코드 매핑."""

import asyncio
import json

import httpx

from frontier_core.academy.review import _map_error, review_task_for
from frontier_core.clients.memory import MemoryClient, MemoryClientError
from frontier_core.errors import Conflict, NotFound, UpstreamError


def test_review_task_shape():
    task = review_task_for("1234567890ab", {"namespace": "employee:cio", "source": "core.task", "content": "내용"})
    assert task.employee_id == "risk-manager" and task.kind == "review"
    assert task.dedupe_key == "memory-review:1234567890ab" and "내용" in task.instruction


def test_client_list_get_and_change_status():
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.method, request.url.path, str(request.url.query, "utf-8") if isinstance(request.url.query, bytes) else str(request.url.query), request.content))
        if request.method == "GET" and request.url.path.endswith("/memories"):
            return httpx.Response(200, json=[{"id": "m1"}])
        if request.method == "GET":
            return httpx.Response(200, json={"id": "m1", "status": "candidate"})
        return httpx.Response(200, json={"id": "m1", "status": "verified"})

    client = MemoryClient("http://memory", transport=httpx.MockTransport(handler))

    async def run():
        listed = await client.list_memories(["employee:cio"], ["candidate"], limit=10)
        one = await client.get_memory("m1")
        changed = await client.change_status("m1", "verified", "core:ceo", "근거 확인", [{"type": "url"}])
        return listed, one, changed

    listed, one, changed = asyncio.run(run())
    assert listed == [{"id": "m1"}] and one["status"] == "candidate" and changed["status"] == "verified"
    assert "status=candidate" in seen[0][2] and "namespace=employee%3Acio" in seen[0][2]
    assert seen[2][1] == "/api/v1/memories/m1/verify"
    assert json.loads(seen[2][3])["actor"] == "core:ceo"


def test_error_mapping():
    assert isinstance(_map_error(MemoryClientError("x", 404)), NotFound)
    assert isinstance(_map_error(MemoryClientError("x", 409)), Conflict)
    assert isinstance(_map_error(MemoryClientError("x", None)), UpstreamError)
