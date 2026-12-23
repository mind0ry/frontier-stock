"""재생 비교 API: 지수·정량·AI·정량+AI를 같은 과거 구간에서 비교하는 실행의 등록(`POST /api/v1/replay-comparisons`, Idempotency-Key), 조회, 취소."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Header, Query, Response, status

from frontier_core.api.deps import SessionDep, SettingsDep
from frontier_core.errors import DomainError, to_http
from frontier_core.replay import service
from frontier_core.replay.schemas import ReplayComparisonCreate, ReplayComparisonOut

router = APIRouter(prefix="/api/v1/replay-comparisons", tags=["replay"])


@router.post("", response_model=ReplayComparisonOut, status_code=status.HTTP_202_ACCEPTED,
             responses={200: {"model": ReplayComparisonOut, "description": "같은 Idempotency-Key로 이미 등록된 비교"}})
async def create(body: ReplayComparisonCreate, response: Response, session: SessionDep, settings: SettingsDep,
                 idempotency_key: Annotated[str | None, Header(max_length=200)] = None):
    """비교를 등록한다. worker가 이어서 진행하며 GET으로 진행 상황과 결과를 본다."""
    try:
        run, created = await service.create(session, body, settings.allow_synthetic_market_data, idempotency_key)
    except DomainError as exc:
        raise to_http(exc)
    if not created:
        response.status_code = status.HTTP_200_OK
    return run


@router.get("", response_model=list[ReplayComparisonOut])
async def list_runs(session: SessionDep, limit: Annotated[int, Query(ge=1, le=100)] = 20):
    return await service.list_runs(session, limit)


@router.get("/{run_id}", response_model=ReplayComparisonOut)
async def get(run_id: uuid.UUID, session: SessionDep):
    try:
        return await service.get(session, run_id)
    except DomainError as exc:
        raise to_http(exc)


@router.post("/{run_id}/cancel", response_model=ReplayComparisonOut)
async def cancel(run_id: uuid.UUID, session: SessionDep):
    """진행을 멈추고 남은 AI 업무를 취소한다. 이미 만든 계좌와 기록은 남는다."""
    try:
        return await service.cancel(session, run_id)
    except DomainError as exc:
        raise to_http(exc)
