"""문서 본문 추출: 텍스트·마크다운·HTML(trafilatura, 실패 시 표준 HTMLParser)·PDF(pypdf)에서 순수 텍스트를 뽑는다.

문서 내용은 데이터로만 다룬다. 문서 안의 지시문을 실행하거나 따르지 않는다(MASTER_PROMPT §4).
"""

import io
import re
import unicodedata
from dataclasses import dataclass, field
from html.parser import HTMLParser

SUPPORTED_MIME = ("text/plain", "text/markdown", "text/html", "application/pdf")
MAX_BYTES = 10 * 1024 * 1024


class ParseError(ValueError):
    pass


@dataclass
class ParsedDocument:
    text: str
    meta: dict = field(default_factory=dict)


def normalize_text(text: str) -> str:
    """NFKC 정규화, 줄 끝 공백 제거, 3줄 이상 빈 줄 축소."""
    text = unicodedata.normalize("NFKC", text).replace("\r\n", "\n").replace("\r", "\n")
    text = "\n".join(line.rstrip() for line in text.split("\n"))
    return re.sub(r"\n{3,}", "\n\n", text).strip()


class _TextOnly(HTMLParser):
    _SKIP = {"script", "style", "noscript", "head"}
    _BLOCK = {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "section", "article"}

    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []
        self._skip_depth = 0

    def handle_starttag(self, tag, attrs):
        if tag in self._SKIP:
            self._skip_depth += 1
        elif tag in self._BLOCK:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in self._SKIP and self._skip_depth:
            self._skip_depth -= 1
        elif tag in self._BLOCK:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self._skip_depth:
            self.parts.append(data)


def _html_to_text(raw: str) -> tuple[str, str]:
    try:
        import trafilatura

        extracted = trafilatura.extract(raw, include_comments=False, include_tables=True)
        if extracted and extracted.strip():
            return extracted, "trafilatura"
    except Exception:  # 추출기 실패 시 단순 파서로 대체
        pass
    parser = _TextOnly()
    parser.feed(raw)
    return "".join(parser.parts), "html.parser"


def _pdf_to_text(data: bytes) -> tuple[str, int]:
    try:
        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(data))
        pages = [page.extract_text() or "" for page in reader.pages]
    except Exception as exc:
        raise ParseError(f"invalid pdf: {exc}") from exc
    return "\n\n".join(pages), len(pages)


def extract(mime_type: str, data: bytes) -> ParsedDocument:
    if mime_type not in SUPPORTED_MIME:
        raise ParseError(f"unsupported mime type {mime_type}")
    if len(data) > MAX_BYTES:
        raise ParseError(f"document too large: {len(data)} bytes > {MAX_BYTES}")
    meta: dict = {"bytes": len(data), "mime_type": mime_type}
    if mime_type == "application/pdf":
        text, pages = _pdf_to_text(data)
        meta.update(pages=pages, extractor="pypdf")
    else:
        try:
            raw = data.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ParseError("text documents must be UTF-8") from exc
        if mime_type == "text/html":
            text, extractor = _html_to_text(raw)
            meta["extractor"] = extractor
        else:
            text = raw
    text = normalize_text(text)
    if not text:
        raise ParseError("no extractable text (scanned PDF needs OCR, not supported yet)")
    return ParsedDocument(text=text, meta=meta)
