"""판단 평가 API: 평가 실행(`POST /api/v1/evaluations/run`), 목록, 직원·검토자별 집계(`GET /summary`). worker도 주기적으로 실행한다."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Query, Request

from frontier_core.api.deps import SessionDep, SettingsDep
from frontier_core.errors import UpstreamError, to_http
from frontier_core.evaluation import service
from frontier_core.evaluation.schemas import EvaluationOut, EvaluationRunOut, SummaryOut

router = APIRouter(prefix="/api/v1/evaluations", tags=["evaluations"])


@router.post("/run", response_model=EvaluationRunOut)
async def run(request: Request, session: SessionDep, settings: SettingsDep):
    analytics = getattr(request.app.state, "analytics_client", None)
    if analytics is None:
        raise to_http(UpstreamError("analytics client is not configured"))
    return await service.evaluate_due(session, analytics, settings.allow_synthetic_market_data)


@router.get("", response_model=list[EvaluationOut])
async def list_evaluations(
    session: SessionDep, decision_id: uuid.UUID | None = None, limit: Annotated[int, Query(ge=1, le=500)] = 100
):
    return await service.list_evaluations(session, decision_id, limit)


@router.get("/summary", response_model=SummaryOut)
async def summary(session: SessionDep, include_synthetic: bool = False, replay: bool = False, reference: bool = False):
    """합성 데이터 평가는 기본으로 제외한다. 과거 재생 판단은 replay=true로 따로 본다.
    모델 학습 종료일 이전이거나 종료일을 모르는 재생 판단은 참고용이라 reference=true로만 볼 수 있다.
    표본이 적으면 능력이 아니라 우연일 수 있다."""
    return await service.summary(session, include_synthetic, replay, reference)
