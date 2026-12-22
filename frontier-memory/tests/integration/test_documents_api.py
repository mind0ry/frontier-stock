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
