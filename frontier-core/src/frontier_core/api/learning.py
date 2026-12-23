"""학습 루프 API: 후보 전달 상태(`GET /api/v1/learning/outbox/stats`), 복기 교훈(`GET /lessons`), 기억 후보 목록(memory 조회 대행),
조건별 모의 매매 연구에서 확인된 규칙 등록(`POST /pattern-studies/{id}/memories`),
후보 승인·거절(`POST /api/v1/learning/candidates/{memory_id}/approve|reject`, CEO 또는 memory:verify 권한 직원)."""

import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select

from frontier_core.academy import lesson_checks, pattern_memory, review
from frontier_core.academy.models import MemoryOutbox
from frontier_core.api.deps import RequestIdDep, SessionDep
from frontier_core.clients.memory import MemoryClient, MemoryClientError
from frontier_core.errors import DomainError, UpstreamError, to_http

router = APIRouter(prefix="/api/v1/learning", tags=["learning"])


class CandidateDecision(BaseModel):
    # "ceo" 또는 memory:verify 권한이 있는 직원 ID (예: risk-manager)
    actor: str = Field(min_length=1, max_length=50)
    reason: str = Field(min_length=1, max_length=2000)
    evidence: list[dict[str, Any]] = Field(default_factory=list)


class LessonOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    decision_id: uuid.UUID
    employee_id: str
    rule: str
    applies_when: str
    horizon_days: int
    run_mode: str
    provider: str
    synthetic: bool
    learned_until: datetime
    status: str
    examined: int
    applied: int
    hits: int
    chance_probability: float | None
    concluded_at: datetime | None
    created_at: datetime


def _memory(request: Request) -> MemoryClient:
    client = getattr(request.app.state, "memory_client", None)
    if client is None:
        raise to_http(UpstreamError("memory client is not configured"))
    return client


@router.get("/outbox/stats", response_model=dict[str, int])
async def outbox_stats(session: SessionDep):
    rows = (await session.execute(select(MemoryOutbox.status, func.count()).group_by(MemoryOutbox.status))).all()
    return {"pending": 0, "sent": 0, "failed": 0, **{status: count for status, count in rows}}


@router.get("/lessons", response_model=list[LessonOut])
async def list_lessons(
    session: SessionDep, status: Literal["testing", "confirmed", "refuted", "inconclusive"] | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
):
    """복기에서 나온 교훈과 다른 기간에서 재확인한 결과. confirmed만 기억 후보가 된다."""
    return await lesson_checks.list_lessons(session, status, limit)


class PatternImportOut(BaseModel):
    # 재확인된 규칙 수와 이번에 새로 대기열에 넣은 수
    confirmed: int
    queued: int


@router.post("/pattern-studies/{study_id}/memories", response_model=PatternImportOut)
async def import_patterns(study_id: uuid.UUID, request: Request, session: SessionDep, request_id: RequestIdDep):
    """analytics 연구에서 뒤 기간까지 확인된 규칙만 공용 기억 후보로 보낸다. 승격은 따로 승인한다."""
    try:
        return await pattern_memory.import_study(session, request.app.state.analytics_client, str(study_id), request_id)
    except DomainError as exc:
        raise to_http(exc)


@router.get("/candidates", response_model=list[dict[str, Any]])
async def list_candidates(
    request: Request,
    request_id: RequestIdDep,
    namespace: Annotated[list[str] | None, Query()] = None,
    mode: Annotated[list[str] | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
):
    try:
        return await _memory(request).list_memories(namespace, ["candidate"], mode, limit, request_id)
    except MemoryClientError as exc:
        raise to_http(UpstreamError(f"memory unavailable: {exc}"))


async def _decide(request: Request, session, memory_id: str, body: CandidateDecision, approve: bool, request_id):
    try:
        return await review.decide(
            session, _memory(request), memory_id, approve, body.actor, body.reason, body.evidence, request_id
        )
    except DomainError as exc:
        raise to_http(exc)


@router.post("/candidates/{memory_id}/approve", response_model=dict[str, Any])
async def approve(memory_id: str, body: CandidateDecision, request: Request, session: SessionDep,
                  request_id: RequestIdDep):
    return await _decide(request, session, memory_id, body, True, request_id)


@router.post("/candidates/{memory_id}/reject", response_model=dict[str, Any])
async def reject(memory_id: str, body: CandidateDecision, request: Request, session: SessionDep,
                 request_id: RequestIdDep):
    return await _decide(request, session, memory_id, body, False, request_id)
