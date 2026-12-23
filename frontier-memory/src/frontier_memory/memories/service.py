"""기억 비즈니스 로직: 멱등 후보 등록, 상태 전이 검증·이력 기록, 하이브리드 검색(bigram 토큰 FTS+trigram+벡터, RRF)."""

import hashlib
import json
import uuid
from datetime import datetime

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from frontier_memory.embeddings import Embedder
from frontier_memory.indexing.tokenizer import to_search_text, to_websearch_query
from frontier_memory.memories.models import Memory, MemoryStatusChange
from frontier_memory.memories.schemas import MemoryCandidateCreate, SearchRequest, StatusChangeRequest
from frontier_memory.retrieval.hybrid import rrf_fuse

TRANSITIONS: dict[str, set[str]] = {
    "candidate": {"verified", "rejected"},
    "verified": {"superseded"},
}
# 키워드 후보로 인정할 최소 word_similarity (pg_trgm). 실측 후 보정 필요.
KEYWORD_MIN_SIMILARITY = 0.3
CANDIDATE_POOL_FACTOR = 4


class MemoryNotFound(Exception):
    pass


class InvalidTransition(Exception):
    def __init__(self, from_status: str, to_status: str):
        super().__init__(f"cannot change status from {from_status} to {to_status}")


class IdempotencyConflict(Exception):
    pass


def check_transition(from_status: str, to_status: str) -> None:
    if to_status not in TRANSITIONS.get(from_status, set()):
        raise InvalidTransition(from_status, to_status)


def request_fingerprint(data: MemoryCandidateCreate) -> str:
    payload = json.dumps(data.model_dump(mode="json"), sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(payload.encode()).hexdigest()


def _find_by_key(session: Session, key: str, fingerprint: str) -> Memory | None:
    existing = session.scalar(select(Memory).where(Memory.idempotency_key == key))
    if existing is not None and existing.request_hash != fingerprint:
        raise IdempotencyConflict(key)
    return existing


def create_candidate(
    session: Session,
    data: MemoryCandidateCreate,
    embedder: Embedder | None,
    idempotency_key: str | None = None,
) -> tuple[Memory, bool]:
    """기억 후보 등록. 반환: (기억, 새로 생성 여부). 같은 키+같은 요청은 기존 기억을 반환한다."""
    fingerprint = request_fingerprint(data)
    if idempotency_key and (existing := _find_by_key(session, idempotency_key, fingerprint)):
        return existing, False

    memory = Memory(
        id=uuid.uuid4(),
        namespace=data.namespace,
        kind=data.kind,
        content=data.content,
        search_text=to_search_text(data.content),
        status="candidate",
        mode=data.mode,
        source=data.source,
        source_ref=data.source_ref,
        observed_at=data.observed_at,
        valid_from=data.valid_from,
        valid_until=data.valid_until,
        metadata_=data.metadata,
        idempotency_key=idempotency_key,
        request_hash=fingerprint,
    )
    if embedder is not None:
        memory.embedding = embedder.embed_passages([data.content])[0]
        memory.embedding_model = embedder.model_name
    session.add(memory)
    session.add(
        MemoryStatusChange(
            memory_id=memory.id,
            from_status=None,
            to_status="candidate",
            actor=data.source,
            reason="candidate submitted",
        )
    )
    try:
        session.commit()
    except IntegrityError:
        # 같은 키로 동시에 들어온 요청: 먼저 커밋된 기억을 반환한다.
        session.rollback()
        if idempotency_key and (existing := _find_by_key(session, idempotency_key, fingerprint)):
            return existing, False
        raise
    return memory, True


def get_memory(session: Session, memory_id: uuid.UUID) -> Memory:
    memory = session.get(Memory, memory_id)
    if memory is None:
        raise MemoryNotFound(memory_id)
    return memory


def list_memories(
    session: Session,
    namespaces: list[str] | None = None,
    statuses: list[str] | None = None,
    modes: list[str] | None = None,
    kinds: list[str] | None = None,
    limit: int = 50,
    offset: int = 0,
) -> list[Memory]:
    """조건별 기억 목록 (최근 생성순). 검증 대기 후보 조회 등에 쓴다."""
    query = select(Memory).order_by(Memory.created_at.desc(), Memory.id).limit(limit).offset(offset)
    if namespaces:
        query = query.where(Memory.namespace.in_(namespaces))
    if statuses:
        query = query.where(Memory.status.in_(statuses))
    if modes:
        query = query.where(Memory.mode.in_(modes))
    if kinds:
        query = query.where(Memory.kind.in_(kinds))
    return list(session.scalars(query))


def change_status(session: Session, memory_id: uuid.UUID, req: StatusChangeRequest) -> Memory:
    memory = session.get(Memory, memory_id, with_for_update=True)
    if memory is None:
        raise MemoryNotFound(memory_id)
    check_transition(memory.status, req.status)
    session.add(
        MemoryStatusChange(
            memory_id=memory.id,
            from_status=memory.status,
            to_status=req.status,
            actor=req.actor,
            reason=req.reason,
            evidence=req.evidence,
        )
    )
    memory.status = req.status
    session.commit()
    session.refresh(memory)
    return memory


def _status_at(as_of: datetime):
    """as_of 당시의 상태. 아직 등록되지 않았으면 NULL이라 어떤 상태 조건에도 맞지 않는다."""
    return (
        select(MemoryStatusChange.to_status)
        .where(MemoryStatusChange.memory_id == Memory.id, MemoryStatusChange.created_at <= as_of)
        .order_by(MemoryStatusChange.created_at.desc())
        .limit(1)
        .correlate(Memory)
        .scalar_subquery()
    )


def _status(req: SearchRequest):
    return _status_at(req.as_of) if req.point_in_time else Memory.status


def _filters(req: SearchRequest) -> list:
    filters = [Memory.namespace.in_(req.namespaces), _status(req).in_(req.statuses)]
    if req.kinds:
        filters.append(Memory.kind.in_(req.kinds))
    if req.modes:
        filters.append(Memory.mode.in_(req.modes))
    if req.sources:
        filters.append(Memory.source.in_(req.sources))
    if req.as_of:
        filters += [
            Memory.observed_at <= req.as_of,
            or_(Memory.valid_from.is_(None), Memory.valid_from <= req.as_of),
            or_(Memory.valid_until.is_(None), Memory.valid_until > req.as_of),
        ]
    return filters


def search(
    session: Session, req: SearchRequest, embedder: Embedder | None
) -> list[tuple[Memory, str, float, int | None, int | None]]:
    """키워드(FTS + trigram) + 벡터 검색을 RRF로 결합. 반환: (기억, 검색 시점의 상태, 점수, 키워드 순위, 벡터 순위)."""
    filters = _filters(req)
    pool = req.limit * CANDIDATE_POOL_FACTOR

    # 키워드: bigram 토큰 OR 검색(FTS) + 원문 trigram 유사도. 토큰이 없으면 trigram만 사용.
    similarity = func.word_similarity(req.query, Memory.content)
    keyword_match = similarity >= KEYWORD_MIN_SIMILARITY
    keyword_score = similarity
    if websearch := to_websearch_query(req.query):
        tsquery = func.websearch_to_tsquery("simple", websearch)
        keyword_match = or_(Memory.search_tsv.op("@@")(tsquery), keyword_match)
        keyword_score = func.ts_rank(Memory.search_tsv, tsquery) + similarity
    keyword_ids = session.scalars(
        select(Memory.id)
        .where(*filters, keyword_match)
        .order_by(keyword_score.desc(), Memory.id)
        .limit(pool)
    ).all()

    vector_ids: list[uuid.UUID] = []
    if embedder is not None:
        query_vec = embedder.embed_query(req.query)
        vector_ids = session.scalars(
            select(Memory.id)
            .where(*filters, Memory.embedding_model == embedder.model_name, Memory.embedding.is_not(None))
            .order_by(Memory.embedding.cosine_distance(query_vec), Memory.id)
            .limit(pool)
        ).all()

    fused = rrf_fuse([keyword_ids, vector_ids])[: req.limit]
    if not fused:
        return []
    rows = session.execute(select(Memory, _status(req)).where(Memory.id.in_([f[0] for f in fused])))
    by_id = {memory.id: (memory, status) for memory, status in rows}
    return [(*by_id[mid], score, ranks[0], ranks[1]) for mid, score, ranks in fused]
