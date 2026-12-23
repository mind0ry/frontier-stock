"""문서 API 통합 테스트 (실제 PostgreSQL 필요): 등록·청크 생성, 같은 내용 중복 방지, HTML base64 등록, 한국어 청크 검색, as_of·namespace 필터, 잘못된 문서 거부."""

import base64

DOC = {
    "namespace": "shared",
    "title": "반도체 업황 보고서",
    "source": "integration-test",
    "mode": "dev",
    "observed_at": "2026-06-01T00:00:00Z",
}


def test_ingest_dedupe_and_detail(client):
    text = "\n\n".join(["HBM 수요가 급증하면서 메모리 반도체 가격이 상승했다. " * 10] * 5)
    first = client.post("/api/v1/documents", json={**DOC, "text": text})
    again = client.post("/api/v1/documents", json={**DOC, "text": text})
    assert (first.status_code, again.status_code) == (201, 200)
    doc = first.json()
    assert doc["id"] == again.json()["id"] and doc["chunk_count"] >= 2
    detail = client.get(f"/api/v1/documents/{doc['id']}", params={"include_chunks": "true"}).json()
    assert len(detail["chunks"]) == doc["chunk_count"]


def test_html_base64_and_search(client):
    html = "<html><body><p>공급망 차질로 장비 납기가 지연되었다.</p><p>추가 투자 계획 발표.</p></body></html>"
    body = {**DOC, "title": "장비 공급망", "mime_type": "text/html", "content_base64": base64.b64encode(html.encode()).decode()}
    doc = client.post("/api/v1/documents", json=body).json()
    hits = client.post("/api/v1/documents/search", json={"query": "공급망 지연", "namespaces": ["shared"]}).json()["hits"]
    assert hits and hits[0]["document_id"] == doc["id"] and hits[0]["untrusted"] is True
    assert client.post(
        "/api/v1/documents/search", json={"query": "공급망 지연", "namespaces": ["shared"], "as_of": "2026-01-01T00:00:00Z"}
    ).json()["hits"] == []
    assert client.post("/api/v1/documents/search", json={"query": "공급망", "namespaces": ["other"]}).json()["hits"] == []


def test_invalid_documents(client):
    bad_pdf = {**DOC, "mime_type": "application/pdf", "content_base64": base64.b64encode(b"nope").decode()}
    assert client.post("/api/v1/documents", json=bad_pdf).status_code == 400
    assert client.post("/api/v1/documents", json={**DOC, "content_base64": "%%%"}).status_code == 400


def test_deferred_embedding_is_searchable_first_and_filled_later(client):
    from frontier_memory.config import get_settings
    from frontier_memory.db import _session_factory
    from frontier_memory.documents.backfill import embed_pending
    from frontier_memory.embeddings import get_embedder

    text = "\n\n".join(f"{i}번째 문단. 전력망 투자 확대로 변압기 수주가 늘었다. " * 15 for i in range(6))
    created = client.post("/api/v1/documents", params={"defer_embedding": "true"}, json={**DOC, "text": text})
    assert created.status_code == 202
    url, count = f"/api/v1/documents/{created.json()['id']}", created.json()["chunk_count"]
    assert client.get(url).json()["pending_chunks"] == count > 2

    def hits():
        return client.post("/api/v1/documents/search", json={"query": "변압기 수주", "namespaces": ["shared"]}).json()["hits"]

    assert hits() and all(h["vector_rank"] is None for h in hits())  # 임베딩 전에는 키워드로만 찾는다
    embedder = get_embedder(get_settings())
    with _session_factory()() as session:
        assert embed_pending(session, embedder, batch=2) == 2
        assert client.get(url).json()["pending_chunks"] == count - 2
        while embed_pending(session, embedder):
            pass
    assert client.get(url).json()["pending_chunks"] == 0
    assert any(h["vector_rank"] is not None for h in hits())
    # 같은 내용을 다시 보내면 기존 문서를 돌려준다
    again = client.post("/api/v1/documents", params={"defer_embedding": "true"}, json={**DOC, "text": text})
    assert again.status_code == 200 and again.json()["id"] == created.json()["id"]


def test_backfill_thread_runs_with_app(client, monkeypatch):
    import time

    from fastapi.testclient import TestClient

    from frontier_memory.config import get_settings

    monkeypatch.setattr(get_settings(), "embedding_backfill_poll_seconds", 0.05)
    with TestClient(client.app) as running:
        doc = running.post("/api/v1/documents", params={"defer_embedding": "true"}, json={**DOC, "text": "해운 운임 상승"}).json()
        deadline = time.monotonic() + 10
        while running.get(f"/api/v1/documents/{doc['id']}").json()["pending_chunks"] and time.monotonic() < deadline:
            time.sleep(0.05)
        assert running.get(f"/api/v1/documents/{doc['id']}").json()["pending_chunks"] == 0
