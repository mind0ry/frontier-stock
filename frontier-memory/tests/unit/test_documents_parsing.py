"""문서 추출·청크 분할 단위 테스트: 텍스트 정규화, HTML 본문 추출(스크립트 제거), 잘못된 PDF·인코딩·형식 거부, 청크 길이·순서·겹침·오프셋."""

import pytest

from frontier_memory.chunking.splitter import split
from frontier_memory.documents.schemas import DocumentCreate
from frontier_memory.parsers.extract import ParseError, extract, normalize_text


def test_normalize_text():
    assert normalize_text("ａｂｃ  \r\n\n\n\n다음") == "abc\n\n다음"


def test_html_extraction_drops_scripts():
    html = "<html><head><script>alert(1)</script></head><body><article><p>삼성전자 실적 발표</p>" \
           "<p>영업이익이 증가했다.</p></article></body></html>"
    text = extract("text/html", html.encode()).text
    assert "삼성전자 실적 발표" in text and "alert" not in text


def test_rejects_bad_inputs():
    with pytest.raises(ParseError):
        extract("application/pdf", b"not a pdf")
    with pytest.raises(ParseError):
        extract("text/plain", "한글".encode("cp949"))
    with pytest.raises(ParseError):
        extract("image/png", b"x")
    with pytest.raises(ParseError):
        extract("text/plain", b"   ")


def test_split_respects_size_order_and_offsets():
    paragraphs = [f"문단 {i}. " + "가나다라마바사 " * 20 for i in range(10)]
    text = "\n\n".join(paragraphs)
    chunks = split(text, max_chars=400, overlap=50)
    assert len(chunks) > 3
    assert [c.seq for c in chunks] == list(range(len(chunks)))
    assert all(len(c.content) <= 400 + 50 for c in chunks)
    assert all(text[c.start : c.end].strip() == c.content for c in chunks)
    assert all(b.start < a.end for a, b in zip(chunks, chunks[1:]))  # 겹침
    assert chunks[0].start == 0 and chunks[-1].end == len(text)


def test_split_long_paragraph_without_breaks():
    chunks = split("가" * 2000, max_chars=500, overlap=0)
    assert [len(c.content) for c in chunks] == [500, 500, 500, 500]


def test_document_body_validation():
    base = {"namespace": "shared", "title": "t", "source": "s", "observed_at": "2026-12-01T00:00:00Z"}
    with pytest.raises(ValueError):
        DocumentCreate(**base)
    with pytest.raises(ValueError):
        DocumentCreate(**base, text="a", content_base64="YQ==")
    with pytest.raises(ValueError):
        DocumentCreate(**base, text="a", mime_type="application/pdf")
    assert DocumentCreate(**base, text="a").mode == "general"
