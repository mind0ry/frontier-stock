"""기억 검색 요청 테스트: 과거 재현(as_of)이면 그 시점의 기억 상태를 요구하고, 평소에는 현재 상태로 찾는다."""

import asyncio
import json

import httpx

from frontier_core.clients.memory import MemoryClient


def test_as_of_search_asks_for_state_of_that_moment():
    bodies = []

    def handler(request):
        bodies.append(json.loads(request.content))
        return httpx.Response(200, json={"hits": []})

    client = MemoryClient("http://memory", transport=httpx.MockTransport(handler))

    async def run():
        await client.search("금리", ["shared"], as_of="2026-01-02T00:00:00+00:00")
        await client.search("금리", ["shared"])

    asyncio.run(run())
    assert bodies[0]["point_in_time"] is True and bodies[0]["as_of"] == "2026-01-02T00:00:00+00:00"
    assert "point_in_time" not in bodies[1] and "as_of" not in bodies[1]
