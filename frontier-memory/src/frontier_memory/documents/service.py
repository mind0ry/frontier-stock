"""문서 로직: 등록(본문 추출 → 정규화 → 내용 해시 중복 확인 → 청크 분할 → 색인·임베딩), 조회, 청크 하이브리드 검색(FTS+trigram+벡터, RRF).

같은 namespace에 같은 내용(정규화 후 sha256)이 이미 있으면 새로 만들지 않고 기존 문서를 돌려준다.
"""

import base64
import binascii
import hashlib
import uuid

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from frontier_memory.chunking.splitter import split
from frontier_memory.documents.models import Document, DocumentChunk
from frontier_memory.documents.schemas import DocumentCreate, DocumentSearchRequest
from frontier_memory.embeddings import Embedder
from frontier_memory.indexing.tokenizer import to_search_text, to_websearch_query
from frontier_memory.parsers.extract import ParseError, extract, normalize_text
from frontier_memory.retrieval.hybrid import rrf_fuse

KEYWORD_MIN_SIMILARITY = 0.3
CANDIDATE_POOL_FACTOR = 4
EMBED_BATCH = 32


class DocumentNotFound(Exception):
    pass


class InvalidDocument(Exception):
    pass


def _body(data: DocumentCreate) -> tuple[str, dict]:
    try:
        if data.text is not None:
            if data.mime_type == "text/html":
                parsed = extract("text/html", data.text.encode("utf-8"))
                return parsed.text, parsed.meta
            return normalize_text(data.text), {"mime_type": data.mime_type}
        raw = base64.b64decode(data.content_base64, validate=True)
        parsed = extract(data.mime_type, raw)
        return parsed.text, parsed.meta
    except (ParseError, binascii.Error, ValueError) as exc:
        raise InvalidDocument(str(exc)) from exc


def ingest(session: Session, data: DocumentCreate, embedder: Embedder | None) -> tuple[Document, bool]:
    """embedder가 None이면 임베딩 없이 저장한다. 반환: (문서, 새로 생성 여부)."""
    text, meta = _body(data)
    if not text:
        raise InvalidDocument("empty document")
    content_hash = hashlib.sha256(text.encode("utf-8")).hexdigest()
    existing = session.scalar(
        select(Document).where(Document.namespace == data.namespace, Document.content_hash == content_hash)
    )
    if existing is not None:
        return existing, False

    chunks = split(text)
    document = Document(
        id=uuid.uuid4(),
        namespace=data.namespace,
        title=data.title,
        source=data.source,
        source_ref=data.source_ref,
        mode=data.mode,
        mime_type=data.mime_type,
        published_at=data.published_at,
        observed_at=data.observed_at,
        content_hash=content_hash,
        text=text,
        chunk_count=len(chunks),
        metadata_={**data.metadata, "extraction": meta},
    )
    session.add(document)
    vectors: list[list[float] | None] = [None] * len(chunks)
    if embedder is not None:
        for i in range(0, len(chunks), EMBED_BATCH):
            batch = chunks[i : i + EMBED_BATCH]
            for j, vec in enumerate(embedder.embed_passages([c.content for c in batch])):
                vectors[i + j] = vec
    for chunk, vector in zip(chunks, vectors):
        session.add(
            DocumentChunk(
                document_id=document.id,
                seq=chunk.seq,
                char_start=chunk.start,
                char_end=chunk.end,
                content=chunk.content,
                search_text=to_search_text(f"{data.title} {chunk.content}" if chunk.seq == 0 else chunk.content),
                embedding=vector,
                embedding_model=embedder.model_name if embedder is not None else None,
            )
        )
    try:
        session.commit()
    except IntegrityError:
        # 같은 내용이 동시에 등록된 경우
        session.rollback()
        existing = session.scalar(
            select(Document).where(Document.namespace == data.namespace, Document.content_hash == content_hash)
        )
        if existing is None:
            raise
        return existing, False
    session.refresh(document)
    return document, True


def get_document(session: Session, document_id: uuid.UUID) -> Document:
    document = session.get(Document, document_id)
    if document is None:
        raise DocumentNotFound(document_id)
    return document


def pending_chunks(session: Session, document_id: uuid.UUID) -> int:
    return session.scalar(
        select(func.count()).select_from(DocumentChunk)
        .where(DocumentChunk.document_id == document_id, DocumentChunk.embedding_model.is_(None))
    )


def chunks_of(session: Session, document_id: uuid.UUID) -> list[DocumentChunk]:
    return list(
        session.scalars(select(DocumentChunk).where(DocumentChunk.document_id == document_id).order_by(DocumentChunk.seq))
    )


def list_documents(session: Session, namespaces: list[str] | None, limit: int, offset: int) -> list[Document]:
    query = select(Document).order_by(Document.created_at.desc(), Document.id).limit(limit).offset(offset)
    if namespaces:
        query = query.where(Document.namespace.in_(namespaces))
    return list(session.scalars(query))


def search(session: Session, req: DocumentSearchRequest, embedder: Embedder | None) -> list[tuple]:
    """반환: (청크, 문서, 점수, 키워드 순위, 벡터 순위) 목록."""
    filters = [Document.namespace.in_(req.namespaces)]
    if req.modes:
        filters.append(Document.mode.in_(req.modes))
    if req.sources:
        filters.append(Document.source.in_(req.sources))
    if req.as_of:
        filters.append(Document.observed_at <= req.as_of)
    pool = req.limit * CANDIDATE_POOL_FACTOR
    base = select(DocumentChunk.id).join(Document, Document.id == DocumentChunk.document_id).where(*filters)

    similarity = func.word_similarity(req.query, DocumentChunk.content)
    match = similarity >= KEYWORD_MIN_SIMILARITY
    score = similarity
    if websearch := to_websearch_query(req.query):
        tsquery = func.websearch_to_tsquery("simple", websearch)
        match = or_(DocumentChunk.search_tsv.op("@@")(tsquery), match)
        score = func.ts_rank(DocumentChunk.search_tsv, tsquery) + similarity
    keyword_ids = session.scalars(base.where(match).order_by(score.desc(), DocumentChunk.id).limit(pool)).all()

    vector_ids: list[uuid.UUID] = []
    if embedder is not None:
        query_vec = embedder.embed_query(req.query)
        vector_ids = session.scalars(
            base.where(DocumentChunk.embedding_model == embedder.model_name, DocumentChunk.embedding.is_not(None))
            .order_by(DocumentChunk.embedding.cosine_distance(query_vec), DocumentChunk.id)
            .limit(pool)
        ).all()

    fused = rrf_fuse([keyword_ids, vector_ids])[: req.limit]
    if not fused:
        return []
    rows = session.execute(
        select(DocumentChunk, Document)
        .join(Document, Document.id == DocumentChunk.document_id)
        .where(DocumentChunk.id.in_([f[0] for f in fused]))
    ).all()
    by_id = {chunk.id: (chunk, document) for chunk, document in rows}
    return [(*by_id[cid], score_, ranks[0], ranks[1]) for cid, score_, ranks in fused]
