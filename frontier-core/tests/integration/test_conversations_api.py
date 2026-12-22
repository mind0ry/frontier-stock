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
    assert body["reply"]["provider"] == "mock" and body["reply"]["prompt_version"] == "v2"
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
