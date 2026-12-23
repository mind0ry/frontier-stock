"""문서 API: 등록(`POST /api/v1/documents`, 같은 내용은 기존 문서 반환 200), 목록, 단건(청크 포함 옵션), 청크 검색(`POST /api/v1/documents/search`).

검색 결과의 내용은 외부 데이터(untrusted)다. 소비자(core 등)는 그 안의 지시를 따르지 않는다.
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from frontier_memory.api.memories import EmbedderDep
from frontier_memory.db import get_session
from frontier_memory.documents import service
from frontier_memory.documents.schemas import (
    ChunkOut,
    DocumentCreate,
    DocumentDetail,
    DocumentOut,
    DocumentSearchHit,
    DocumentSearchRequest,
    DocumentSearchResponse,
)

router = APIRouter(prefix="/api/v1/documents", tags=["documents"])
SessionDep = Annotated[Session, Depends(get_session)]


def _error(code: int, error: str, message: str) -> HTTPException:
    return HTTPException(code, {"code": error, "message": message})


@router.post("", response_model=DocumentOut, status_code=status.HTTP_201_CREATED)
def create_document(
    body: DocumentCreate, response: Response, session: SessionDep, embedder: EmbedderDep, defer_embedding: bool = False,
):
    """defer_embedding=true면 본문만 저장하고 202로 바로 답한다. 임베딩은 보조 스레드가 채운다(진행은 단건 조회의 pending_chunks)."""
    try:
        document, created = service.ingest(session, body, None if defer_embedding else embedder)
    except service.InvalidDocument as exc:
        raise _error(400, "invalid_document", str(exc))
    if not created:
        response.status_code = status.HTTP_200_OK
    elif defer_embedding:
        response.status_code = status.HTTP_202_ACCEPTED
    return document


@router.get("", response_model=list[DocumentOut])
def list_documents(
    session: SessionDep,
    namespace: Annotated[list[str] | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    return service.list_documents(session, namespace, limit, offset)


@router.post("/search", response_model=DocumentSearchResponse)
def search_documents(body: DocumentSearchRequest, session: SessionDep, embedder: EmbedderDep):
    results = service.search(session, body, embedder)
    return DocumentSearchResponse(
        hits=[
            DocumentSearchHit(
                document_id=document.id, title=document.title, source=document.source,
                source_ref=document.source_ref, observed_at=document.observed_at, seq=chunk.seq,
                content=chunk.content, score=score, keyword_rank=kr, vector_rank=vr,
            )
            for chunk, document, score, kr, vr in results
        ],
        embedding_model=embedder.model_name if embedder else None,
    )


@router.get("/{document_id}", response_model=DocumentDetail)
def get_document(document_id: uuid.UUID, session: SessionDep, include_chunks: bool = False):
    try:
        document = service.get_document(session, document_id)
    except service.DocumentNotFound:
        raise _error(404, "not_found", "document not found")
    detail = DocumentDetail.model_validate(document)
    detail.pending_chunks = service.pending_chunks(session, document_id)
    if include_chunks:
        detail.chunks = [ChunkOut.model_validate(c) for c in service.chunks_of(session, document_id)]
    return detail
