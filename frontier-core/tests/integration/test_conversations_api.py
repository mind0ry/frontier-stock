"""core API 통합 테스트 (실제 PostgreSQL 필요): 직원 시드 5명, 대화 생성, 메시지 교환·순번, 멱등 재시도, 오류 응답."""

import uuid


def _conversation(client, employee_id="cio"):
    res = client.post("/api/v1/conversations", json={"employee_id": employee_id, "title": "테스트"})
    assert res.status_code == 201
    return res.json()["id"]


def test_employees_seeded(client):
    employees = client.get("/api/v1/employees").json()
    assert [e["id"] for e in employees] == [
        "cio",
        "company-analyst",
        "market-analyst",
        "risk-manager",
        "strategy-researcher",
    ]
    assert client.get("/api/v1/employees/nobody").status_code == 404


def test_message_exchange_and_sequence(client):
    conversation_id = _conversation(client, "risk-manager")
    first = client.post(f"/api/v1/conversations/{conversation_id}/messages", json={"content": "이 종목 위험은?"})
    assert first.status_code == 201
    body = first.json()
    assert body["ceo_message"]["seq"] == 1 and body["reply"]["seq"] == 2
    assert body["reply"]["reply_to_id"] == body["ceo_message"]["id"]
    assert body["reply"]["provider"] == "mock" and body["reply"]["prompt_version"] == "v4"
    assert body["reply"]["usage"]["memory_status"] == "disabled"

    client.post(f"/api/v1/conversations/{conversation_id}/messages", json={"content": "근거는?"})
    messages = client.get(f"/api/v1/conversations/{conversation_id}/messages").json()
    assert [m["seq"] for m in messages] == [1, 2, 3, 4]
    assert [m["role"] for m in messages] == ["ceo", "employee", "ceo", "employee"]
    assert client.get(f"/api/v1/conversations/{conversation_id}/messages?after_seq=2").json()[0]["seq"] == 3


def test_idempotent_message(client):
    conversation_id = _conversation(client)
    key = str(uuid.uuid4())
    url = f"/api/v1/conversations/{conversation_id}/messages"
    first = client.post(url, json={"content": "같은 질문"}, headers={"Idempotency-Key": key})
    again = client.post(url, json={"content": "같은 질문"}, headers={"Idempotency-Key": key})
    assert (first.status_code, again.status_code) == (201, 200)
    assert first.json()["reply"]["id"] == again.json()["reply"]["id"]
    assert client.post(url, json={"content": "다른 질문"}, headers={"Idempotency-Key": key}).status_code == 409
    assert len(client.get(url).json()) == 2


def test_errors(client):
    assert client.post("/api/v1/conversations", json={"employee_id": "nobody"}).status_code == 404
    missing = uuid.uuid4()
    assert client.post(f"/api/v1/conversations/{missing}/messages", json={"content": "x"}).status_code == 404
    assert client.get(f"/api/v1/conversations/{missing}").status_code == 404


def test_question_gets_market_references(client):
    import json

    import httpx

    from frontier_core.api.deps import provider_dep
    from frontier_core.clients.analytics import AnalyticsClient
    from frontier_core.main import app
    from frontier_core.providers.mock import MockProvider

    asked, prompts = [], []

    def handler(request):
        if request.url.path.endswith("/mentions"):
            asked.append(json.loads(request.content)["text"])
            return httpx.Response(200, json=[{"instrument_id": "XKRX:005930"}] if "삼성전자" in asked[-1] else [])
        if request.url.path.endswith("/context"):
            return httpx.Response(200, json={"instrument_id": "XKRX:005930", "name": "삼성전자", "currency": "KRW", "last_trade_date": "2026-12-23",
                                             "data_source": "kis", "indicators": {"close": "70000"}})
        return httpx.Response(200, json=[])

    class Provider(MockProvider):
        async def generate(self, request):
            prompts.append(request.messages)
            return await super().generate(request)

    app.state.analytics_client = AnalyticsClient("http://analytics", transport=httpx.MockTransport(handler))
    app.dependency_overrides[provider_dep] = lambda: Provider()
    try:
        url = f"/api/v1/conversations/{_conversation(client, 'company-analyst')}/messages"
        first = client.post(url, json={"content": "삼성전자 어때?"}, headers={"Idempotency-Key": "k"}).json()
        client.post(url, json={"content": "더 자세히"})
        client.post(url, json={"content": "삼성전자 어때?"}, headers={"Idempotency-Key": "k"})
    finally:
        app.dependency_overrides.clear()
    assert first["reply"]["usage"]["market_instruments"] == ["XKRX:005930"] and first["reply"]["usage"]["reference_count"] == 1
    assert first["ceo_message"]["content"] == "삼성전자 어때?"
    # 이어진 질문은 앞 질문의 종목을 쓰고, 자료는 마지막 메시지에만 있다. 재시도는 자료와 AI를 다시 부르지 않는다
    assert asked == ["삼성전자 어때?", "더 자세히", "삼성전자 어때?"] and len(prompts) == 2
    assert "70,000 KRW" in prompts[1][-1].content and all("<참고자료>" not in m.content for m in prompts[1][:-1])
