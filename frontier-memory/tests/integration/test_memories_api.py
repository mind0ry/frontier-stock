"""기억 API 통합 테스트 (실제 PostgreSQL+pgvector 필요): 후보 등록·멱등성·상태 전이·검색 필터·as_of·한국어 검색."""

import uuid
from datetime import datetime, timezone

BASE = {
    "namespace": "employee:market-analyst",
    "kind": "semantic",
    "mode": "dev",
    "source": "integration-test",
    "observed_at": "2026-12-01T00:00:00Z",
}
EVIDENCE = [{"type": "url", "value": "https://example.com/disclosure"}]


def _create(client, content, key=None, **extra):
    headers = {"Idempotency-Key": key} if key else {}
    return client.post("/api/v1/memories/candidates", json={**BASE, "content": content, **extra}, headers=headers)


def _verify(client, memory_id):
    body = {"status": "verified", "actor": "risk-manager", "reason": "공시 확인", "evidence": EVIDENCE}
    return client.post(f"/api/v1/memories/{memory_id}/verify", json=body)


def _search(client, query, **extra):
    body = {"query": query, "namespaces": [BASE["namespace"]], **extra}
    return client.post("/api/v1/memories/search", json=body)


def test_create_and_get(client):
    res = _create(client, "삼성전자가 HBM3E 공급 계약을 체결했다")
    assert res.status_code == 201
    memory = res.json()
    assert memory["status"] == "candidate"
    assert memory["embedding_model"] == "hash-dev-v1"
    assert client.get(f"/api/v1/memories/{memory['id']}").json()["content"] == memory["content"]


def test_idempotency(client):
    key = str(uuid.uuid4())
    first = _create(client, "같은 요청", key=key)
    again = _create(client, "같은 요청", key=key)
    assert (first.status_code, again.status_code) == (201, 200)
    assert first.json()["id"] == again.json()["id"]
    assert _create(client, "다른 요청", key=key).status_code == 409


def test_status_transitions(client):
    memory_id = _create(client, "전이 테스트").json()["id"]
    assert _verify(client, memory_id).json()["status"] == "verified"
    assert _verify(client, memory_id).status_code == 409
    assert client.get(f"/api/v1/memories/{uuid.uuid4()}").status_code == 404


def test_search_default_returns_only_verified(client):
    verified = _create(client, "SK하이닉스 HBM 증설 발표").json()["id"]
    _verify(client, verified)
    _create(client, "SK하이닉스 HBM 후보 기억")
    hits = _search(client, "하이닉스 HBM").json()["hits"]
    assert [h["memory"]["id"] for h in hits] == [verified]


def test_korean_partial_match(client):
    memory_id = _create(client, "반도체 공급망 차질로 장비 납기가 지연되었다").json()["id"]
    _verify(client, memory_id)
    hits = _search(client, "공급망 지연").json()["hits"]
    assert hits and hits[0]["memory"]["id"] == memory_id
    assert hits[0]["keyword_rank"] == 1


def test_as_of_blocks_future_and_expired(client):
    past = _create(client, "금리 인하 기대", observed_at="2026-01-01T00:00:00Z").json()["id"]
    future = _create(client, "금리 인하 결정", observed_at="2026-06-01T00:00:00Z").json()["id"]
    expired = _create(
        client, "금리 인하 전망 유효기간 종료", observed_at="2025-12-01T00:00:00Z", valid_until="2026-02-01T00:00:00Z"
    ).json()["id"]
    for memory_id in (past, future, expired):
        _verify(client, memory_id)
    hits = _search(client, "금리 인하", as_of="2026-03-01T00:00:00Z").json()["hits"]
    assert {h["memory"]["id"] for h in hits} == {past}


def test_point_in_time_uses_status_of_that_moment(client):
    def now():
        return datetime.now(timezone.utc).isoformat()

    before = now()
    memory_id = _create(client, "금리 인하 기대").json()["id"]
    as_candidate = now()
    _verify(client, memory_id)
    as_verified = now()
    client.post(f"/api/v1/memories/{memory_id}/verify", json={"status": "superseded", "actor": "ceo", "reason": "새 사실"})

    def found(as_of, **extra):
        hits = _search(client, "금리 인하", as_of=as_of, point_in_time=True, **extra).json()["hits"]
        return [(h["memory"]["id"], h["memory"]["status"]) for h in hits]

    assert found(as_verified) == [(memory_id, "verified")]  # 지금은 대체됐지만 그때는 유효했다
    assert found(now()) == [] and found(now(), statuses=["superseded"]) == [(memory_id, "superseded")]
    assert found(as_candidate) == [] and found(as_candidate, statuses=["candidate"]) == [(memory_id, "candidate")]
    assert found(before, statuses=["candidate", "verified", "superseded"]) == []  # 아직 등록되지 않았다
    assert _search(client, "금리 인하", as_of=as_verified).json()["hits"] == []  # 기본값은 현재 상태
    assert _search(client, "금리 인하", point_in_time=True).status_code == 422


def test_namespace_and_mode_filters(client):
    other = _create(client, "다른 직원 기억", namespace="employee:cio").json()["id"]
    paper = _create(client, "모의투자 기억", mode="paper").json()["id"]
    for memory_id in (other, paper):
        _verify(client, memory_id)
    assert _search(client, "기억", modes=["dev"]).json()["hits"] == []
    ids = [h["memory"]["id"] for h in _search(client, "기억").json()["hits"]]
    assert ids == [paper]


def test_list_by_status_and_namespace(client):
    candidate = _create(client, "후보 기억").json()["id"]
    verified = _create(client, "검증 기억").json()["id"]
    _verify(client, verified)
    _create(client, "다른 namespace", namespace="employee:cio")
    url = "/api/v1/memories"
    ids = [m["id"] for m in client.get(url, params={"status": "candidate", "namespace": BASE["namespace"]}).json()]
    assert ids == [candidate]
    assert len(client.get(url, params={"namespace": BASE["namespace"]}).json()) == 2
    assert len(client.get(url, params={"limit": 1}).json()) == 1
