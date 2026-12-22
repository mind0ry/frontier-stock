"""지식 그래프 통합 테스트 (실제 PostgreSQL 필요): 노드 upsert(별칭 병합), 관계 등록·갱신, 이웃 깊이·as_of·상태 필터, namespace 불일치 거부."""

NS = "shared"


def _node(client, name, node_type="company", **extra):
    return client.post("/api/v1/graph/nodes", json={"namespace": NS, "node_type": node_type, "name": name,
                                                    "source": "test", **extra})


def _edge(client, src, dst, relation="supplies", **extra):
    return client.post("/api/v1/graph/edges", json={"src_id": src, "dst_id": dst, "relation": relation,
                                                    "source": "test", **extra})


def test_nodes_edges_and_neighbors(client):
    samsung = _node(client, "삼성전자", aliases=["Samsung"]).json()
    again = _node(client, "삼성전자", aliases=["SEC"])
    assert again.status_code == 200 and set(again.json()["aliases"]) == {"SEC", "Samsung"}
    hanmi = _node(client, "한미반도체").json()
    nvidia = _node(client, "NVIDIA").json()
    semis = _node(client, "반도체", node_type="industry").json()

    assert _edge(client, hanmi["id"], samsung["id"], valid_until="2025-01-01T00:00:00Z").status_code == 201
    assert _edge(client, samsung["id"], nvidia["id"], status="confirmed", evidence=[{"type": "url", "value": "x"}]).status_code == 201
    assert _edge(client, samsung["id"], semis["id"], relation="belongs_to").status_code == 201
    assert _edge(client, samsung["id"], semis["id"], relation="belongs_to", confidence="0.9").status_code == 200
    # 확인된 관계는 같은 출처의 추론으로 낮출 수 없다
    assert _edge(client, samsung["id"], nvidia["id"]).status_code == 409
    # 별칭으로도 찾고, LIKE 와일드카드는 문자 그대로 취급한다
    assert [n["name"] for n in client.get("/api/v1/graph/nodes", params={"q": "samsung"}).json()] == ["삼성전자"]
    assert client.get("/api/v1/graph/nodes", params={"q": "%"}).json() == []

    url = f"/api/v1/graph/nodes/{hanmi['id']}/neighbors"
    one = client.get(url).json()
    assert {n["name"] for n in one["nodes"]} == {"한미반도체", "삼성전자"}
    two = client.get(url, params={"depth": 2}).json()
    assert {n["name"] for n in two["nodes"]} == {"한미반도체", "삼성전자", "NVIDIA", "반도체"}
    expired = client.get(url, params={"depth": 2, "as_of": "2026-01-01T00:00:00Z"}).json()
    assert {n["name"] for n in expired["nodes"]} == {"한미반도체"}
    confirmed = client.get(f"/api/v1/graph/nodes/{samsung['id']}/neighbors", params={"status": "confirmed"}).json()
    assert {n["name"] for n in confirmed["nodes"]} == {"삼성전자", "NVIDIA"}


def test_namespace_mismatch_rejected(client):
    a = _node(client, "A").json()
    b = client.post("/api/v1/graph/nodes", json={"namespace": "employee:cio", "node_type": "company", "name": "B",
                                                 "source": "test"}).json()
    assert _edge(client, a["id"], b["id"]).status_code == 409
