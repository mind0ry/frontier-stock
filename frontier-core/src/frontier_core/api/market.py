"""CEO 화면용 조회 대행: analytics의 모의 계좌·평가액·주문·비교 그룹 평가(AI 사용량 포함)·뉴스·작업 목록, execution의 모의 주문 현황(`GET /api/v1/market/...`)과 서비스 상태(`GET /api/v1/system`).

브라우저는 core만 호출한다. 응답은 analytics 계약(contracts/openapi-v1.json)의 형식을 그대로 전달한다.
"""

import asyncio
import logging
import uuid
from datetime import date
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel
from sqlalchemy import func, select

from frontier_core.api.deps import RequestIdDep, SessionDep, SettingsDep
from frontier_core.clients.analytics import AnalyticsClientError
from frontier_core.clients.execution import ExecutionClientError
from frontier_core.db import _session_factory
from frontier_core.evaluation.usage import by_account
from frontier_core.errors import NotFound, UpstreamError, to_http
from frontier_core.tasks.models import Task

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1", tags=["market"])
Limit = Annotated[int, Query(ge=1, le=200)]


class SystemOut(BaseModel):
    ai_provider: str
    live_trading: bool
    # 서비스 이름 → 정상 여부
    services: dict[str, bool]
    # 업무 상태 → 건수. DB를 읽지 못하면 비어 있다
    tasks: dict[str, int]


class ExecutionOverview(BaseModel):
    available: bool
    kill_switch: dict[str, Any] | None = None
    accounts: list[dict[str, Any]] = []
    orders: list[dict[str, Any]] = []


async def _fetch(request: Request, request_id: str, path: str, **params: Any) -> Any:
    try:
        return await request.app.state.analytics_client.get(path, request_id, params)
    except AnalyticsClientError as exc:
        if exc.status_code == 404:
            raise to_http(NotFound("not found in analytics"))
        raise to_http(UpstreamError(f"analytics unavailable: {exc}"))


@router.get("/market/paper-accounts", response_model=list[dict[str, Any]])
async def paper_accounts(request: Request, request_id: RequestIdDep):
    return await _fetch(request, request_id, "/api/v1/paper/accounts")


@router.get("/market/paper-accounts/{account_id}/equity", response_model=dict[str, Any])
async def equity(account_id: uuid.UUID, request: Request, request_id: RequestIdDep):
    return await _fetch(request, request_id, f"/api/v1/paper/accounts/{account_id}/equity")


@router.get("/market/paper-accounts/{account_id}/orders", response_model=list[dict[str, Any]])
async def orders(account_id: uuid.UUID, request: Request, request_id: RequestIdDep, limit: Limit = 50):
    return await _fetch(request, request_id, f"/api/v1/paper/accounts/{account_id}/orders", limit=limit)


@router.get("/market/paper-comparison", response_model=dict[str, Any])
async def paper_comparison(
    request: Request, request_id: RequestIdDep, session: SessionDep, currency: Literal["KRW", "USD"] = "KRW",
    account_id: Annotated[list[uuid.UUID] | None, Query(max_length=20)] = None, replay: bool = False,
    include_synthetic: bool = False,
):
    """analytics의 비교 그룹 평가에 계좌별 AI 사용량(ai_usage: 판단 수, 업무 수, 토큰)을 붙인다."""
    body = await _fetch(
        request, request_id, "/api/v1/paper/comparison", currency=currency, replay=str(replay).lower(),
        include_synthetic=str(include_synthetic).lower(), **({"account_id": [str(i) for i in account_id]} if account_id else {}))
    if body["accounts"]:
        usage = await by_account(session, [a["account_id"] for a in body["accounts"]],
                                 date.fromisoformat(body["start"]), date.fromisoformat(body["end"]))
        body["accounts"] = [{**a, "ai_usage": usage[a["account_id"]]} for a in body["accounts"]]
    return body


@router.get("/market/news", response_model=list[dict[str, Any]])
async def news(request: Request, request_id: RequestIdDep, settings: SettingsDep, limit: Limit = 50):
    return await _fetch(request, request_id, "/api/v1/news", limit=limit,
                        include_synthetic=str(settings.allow_synthetic_market_data).lower())


@router.get("/market/jobs", response_model=list[dict[str, Any]])
async def jobs(request: Request, request_id: RequestIdDep, limit: Limit = 50):
    return await _fetch(request, request_id, "/api/v1/jobs", limit=limit)


@router.get("/market/execution", response_model=ExecutionOverview)
async def execution(request: Request, request_id: RequestIdDep, limit: Limit = 50):
    """모의 주문 서비스 현황. 선택 서비스이므로 설정하지 않았거나 응답이 없으면 available=false로 답한다."""
    client = getattr(request.app.state, "execution_client", None)
    if client is None:
        return ExecutionOverview(available=False)
    try:
        return ExecutionOverview(available=True, **await client.overview(limit, request_id))
    except ExecutionClientError as exc:
        logger.warning("execution overview unavailable: %s", exc)
        return ExecutionOverview(available=False)


async def _task_counts() -> dict[str, int]:
    async with _session_factory()() as session:
        return dict((await session.execute(select(Task.status, func.count()).group_by(Task.status))).tuples().all())


@router.get("/system", response_model=SystemOut)
async def system(request: Request, settings: SettingsDep):
    """일부 서비스나 DB가 멈춰 있어도 항상 응답한다."""
    async def counts() -> dict[str, int] | None:
        try:
            return await asyncio.wait_for(_task_counts(), timeout=3)
        except Exception:
            return None

    tasks, analytics, memory = await asyncio.gather(
        counts(), request.app.state.analytics_client.is_ready(), request.app.state.memory_client.is_ready())
    return SystemOut(ai_provider=settings.ai_provider, live_trading=settings.live_trading_enabled, tasks=tasks or {},
                     services={"core": tasks is not None, "analytics": analytics, "memory": memory})
