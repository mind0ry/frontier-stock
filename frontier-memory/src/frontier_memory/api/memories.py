"""기억 API: 후보 등록(/candidates), 목록 조회(GET ""), 검색(/search), 단건 조회, 상태 변경(/verify). 도메인 예외를 HTTP 오류로 변환."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from frontier_memory.config import get_settings
from frontier_memory.db import get_session
from frontier_memory.embeddings import Embedder, get_embedder
from frontier_memory.memories import service
from frontier_memory.memories.schemas import (
    ExecutionMode,
    MemoryCandidateCreate,
    MemoryKind,
    MemoryOut,
    MemoryStatus,
    SearchHit,
    SearchRequest,
    SearchResponse,
    StatusChangeRequest,
)

router = APIRouter(prefix="/api/v1/memories", tags=["memories"])

SessionDep = Annotated[Session, Depends(get_session)]


def embedder_dep() -> Embedder | None:
    return get_embedder(get_settings())


EmbedderDep = Annotated[Embedder | None, Depends(embedder_dep)]


def _error(code: int, error: str, message: str) -> HTTPException:
    return HTTPException(code, {"code": error, "message": message})


@router.post("/candidates", response_model=MemoryOut, status_code=status.HTTP_201_CREATED)
def create_candidate(
    body: MemoryCandidateCreate,
    response: Response,
    session: SessionDep,
    embedder: EmbedderDep,
    idempotency_key: Annotated[str | None, Header(max_length=200)] = None,
):
    try:
        memory, created = service.create_candidate(session, body, embedder, idempotency_key)
    except service.IdempotencyConflict:
        raise _error(409, "idempotency_conflict", "Idempotency-Key was used with a different request")
    if not created:
        response.status_code = status.HTTP_200_OK
    return memory


@router.get("", response_model=list[MemoryOut])
def list_memories(
    session: SessionDep,
    namespace: Annotated[list[str] | None, Query()] = None,
    status_filter: Annotated[list[MemoryStatus] | None, Query(alias="status")] = None,
    mode: Annotated[list[ExecutionMode] | None, Query()] = None,
    kind: Annotated[list[MemoryKind] | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    return service.list_memories(session, namespace, status_filter, mode, kind, limit, offset)


@router.post("/search", response_model=SearchResponse)
def search(body: SearchRequest, session: SessionDep, embedder: EmbedderDep):
    results = service.search(session, body, embedder)
    return SearchResponse(
        hits=[
            SearchHit(memory=MemoryOut.model_validate(m).model_copy(update={"status": state}),
                      score=s, keyword_rank=kr, vector_rank=vr)
            for m, state, s, kr, vr in results
        ],
        embedding_model=embedder.model_name if embedder else None,
    )


@router.get("/{memory_id}", response_model=MemoryOut)
def get_memory(memory_id: uuid.UUID, session: SessionDep):
    try:
        return service.get_memory(session, memory_id)
    except service.MemoryNotFound:
        raise _error(404, "not_found", "memory not found")


@router.post("/{memory_id}/verify", response_model=MemoryOut)
def change_status(memory_id: uuid.UUID, body: StatusChangeRequest, session: SessionDep):
    try:
        return service.change_status(session, memory_id, body)
    except service.MemoryNotFound:
        raise _error(404, "not_found", "memory not found")
    except service.InvalidTransition as exc:
        raise _error(409, "invalid_transition", str(exc))
