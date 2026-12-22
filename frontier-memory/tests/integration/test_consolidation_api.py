"""기억 통합 통합 테스트 (실제 PostgreSQL 필요): 묶음 제안, 병합 상태 전이, 모드가 다르면 거부하고 아무것도 바꾸지 않음."""

NS = "employee:cio"


def _memory(client, content, observed, mode="general", verify=False):
    memory = client.post("/api/v1/memories/candidates", json={
        "namespace": NS, "kind": "semantic", "content": content, "mode": mode, "source": "t", "observed_at": observed}).json()
    if verify:
        client.post(f"/api/v1/memories/{memory['id']}/verify", json={
            "status": "verified", "actor": "ceo", "reason": "r", "evidence": [{"type": "note"}]})
    return memory["id"]


def test_suggest_and_merge(client):
    candidate = _memory(client, "HBM 공급이 부족하다", "2026-01-01T00:00:00Z")
    late = _memory(client, "HBM 공급이 부족하다", "2026-03-01T00:00:00Z", verify=True)
    early = _memory(client, "HBM 공급이 부족하다", "2026-02-01T00:00:00Z", verify=True)
    dev = _memory(client, "HBM 공급이 부족하다", "2026-01-01T00:00:00Z", mode="dev")
    _memory(client, "환율이 급등했다", "2026-01-01T00:00:00Z", verify=True)
    found = client.get("/api/v1/consolidation/similar", params={"namespace": NS}).json()
    assert found["scanned"] == 5 and len(found["groups"]) == 1
    assert [m["id"] for m in found["groups"][0]["memories"]] == [early, late, candidate]

    url = "/api/v1/consolidation/merge"
    body = {"survivor_id": early, "actor": "ceo", "reason": "중복"}
    assert client.post(url, json={**body, "duplicate_ids": [late, dev]}).status_code == 409
    assert client.get(f"/api/v1/memories/{late}").json()["status"] == "verified"
    assert client.post(url, json={**body, "survivor_id": candidate, "duplicate_ids": [late]}).status_code == 409
    merged = client.post(url, json={**body, "duplicate_ids": [late, candidate]}).json()
    assert merged["superseded"] == [late] and merged["rejected"] == [candidate]
    assert client.post(url, json={**body, "duplicate_ids": [late]}).status_code == 409


def test_graph_mentions(client):
    def node(name, **extra):
        return client.post("/api/v1/graph/nodes", json={
            "namespace": "shared", "node_type": "company", "name": name, "source": "t", **extra}).json()["id"]

    samsung = node("삼성전자", aliases=["Samsung"], attributes={"instrument_id": "XKRX:005930"})
    hanmi, other = node("한미반도체"), node("무관")
    for src, dst, extra in ((hanmi, samsung, {"valid_from": "2025-01-01T00:00:00Z"}), (samsung, other, {})):
        client.post("/api/v1/graph/edges", json={"src_id": src, "dst_id": dst, "relation": "supplies", "source": "t", **extra})
    url, body = "/api/v1/graph/mentions", {"namespaces": ["shared"]}
    for text in ("[가격 급변] XKRX:005930 분석", "samsung 실적", "삼성전자 검토"):
        res = client.post(url, json={**body, "text": text}).json()
        assert res["mentioned"] == [samsung] and len(res["edges"]) == 2 and len(res["nodes"]) == 3
    # 과거 시점 조회는 유효 시작이 알려진 관계만 쓴다
    past = client.post(url, json={**body, "text": "삼성전자", "as_of": "2025-06-01T00:00:00Z"}).json()
    assert [e["src_id"] for e in past["edges"]] == [hanmi]
    assert client.post(url, json={**body, "text": "없는 회사"}).json()["mentioned"] == []
