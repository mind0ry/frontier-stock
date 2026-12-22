"""기억 통합 API: 비슷한 기억 묶음 제안(`GET /api/v1/consolidation/similar`), 병합(`POST /api/v1/consolidation/merge`)."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from frontier_memory.consolidation import service
from frontier_memory.consolidation.schemas import MergeOut, MergeRequest, SimilarGroup, SimilarGroupsOut
from frontier_memory.db import get_session
from frontier_memory.memories.schemas import MemoryOut
from frontier_memory.memories.service import MemoryNotFound

router = APIRouter(prefix="/api/v1/consolidation", tags=["consolidation"])
SessionDep = Annotated[Session, Depends(get_session)]


@router.get("/similar", response_model=SimilarGroupsOut)
def similar(
    session: SessionDep,
    namespace: Annotated[str, Query(min_length=1, max_length=200)],
    min_similarity: Annotated[float, Query(ge=0.5, le=1)] = 0.95,
    limit: Annotated[int, Query(ge=2, le=1000)] = 500,
):
    """제안만 한다. 유사도가 높아도 내용이 다를 수 있으므로 확인 후 병합한다."""
    scanned, groups = service.suggest(session, namespace, min_similarity, limit)
    return SimilarGroupsOut(scanned=scanned, groups=[
        SimilarGroup(suggested_survivor_id=g[0].id, memories=[MemoryOut.model_validate(m) for m in g]) for g in groups
    ])


@router.post("/merge", response_model=MergeOut)
def merge(body: MergeRequest, session: SessionDep):
    try:
        survivor, superseded, rejected = service.merge(session, body)
    except MemoryNotFound as exc:
        raise HTTPException(404, {"code": "not_found", "message": f"memory {exc} not found"})
    except service.MergeConflict as exc:
        raise HTTPException(409, {"code": "conflict", "message": str(exc)})
    return MergeOut(survivor=MemoryOut.model_validate(survivor), superseded=superseded, rejected=rejected)
