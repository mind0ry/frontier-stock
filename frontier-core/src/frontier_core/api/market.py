"""CEO 화면용 조회 대행: analytics의 모의 계좌·평가액·주문·비교 그룹 평가(AI 사용량 포함)·뉴스·작업 목록,
execution의 모의 주문 현황(`GET /api/v1/market/...`)과 서비스 상태(`GET /api/v1/system`).

브라우저는 core만 호출한다. 응답은 analytics 계약(contracts/openapi-v1.json)의 형식을 그대로 전달한다.
"""

import asyncio
import logging
import uuid
from datetime import date
from decimal import Decimal
from typing import Annotated, Any, Literal, NoReturn

from fastapi import APIRouter, Header, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from frontier_core.api.deps import RequestIdDep, SessionDep, SettingsDep
from frontier_core.clients.analytics import AnalyticsClientError
from frontier_core.clients.execution import ExecutionClientError
from frontier_core.db import session_factory
from frontier_core.evaluation.usage import by_account
from frontier_core.errors import DomainError, NotFound, UpstreamError, to_http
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


class WithdrawalIn(BaseModel):
    """실제로 출금한 금액. 비우면 출금 예정 금액 전부."""

    amount: Decimal | None = Field(default=None, gt=0, max_digits=18, decimal_places=2)
    note: str | None = Field(default=None, max_length=200)


class DepositIn(BaseModel):
    """계좌에 더 넣은 금액."""

    amount: Decimal = Field(gt=0, max_digits=18, decimal_places=2)
    note: str | None = Field(default=None, max_length=200)


def _refused(exc: AnalyticsClientError, reason: str) -> NoReturn:
    if exc.status_code == 404:
        raise to_http(NotFound("paper account not found"))
    if exc.status_code in (400, 409):
        raise to_http(DomainError(reason))
    raise to_http(UpstreamError(f"analytics unavailable: {exc}"))


class ReserveIn(BaseModel):
    """출금 예정 금액. 0이면 해제한다."""

    amount: Decimal = Field(ge=0, max_digits=18, decimal_places=2)
    note: str | None = Field(default=None, max_length=200)


@router.post("/market/paper-accounts/{account_id}/reserve", response_model=dict[str, Any])
async def reserve_cash(account_id: uuid.UUID, body: ReserveIn, request: Request, request_id: RequestIdDep):
    """모의 계좌의 출금 예정 금액을 정한다. 그 금액은 매수에 쓰지 않고, 현금이 모자라면 보유 종목을 파는 가상 주문이 나간다.

    화면 로그인은 조회만 할 수 있어 이 주소를 쓸 수 없다. Telegram 봇(서비스 토큰)이 CEO의 요청을 전달할 때 쓴다.
    """
    try:
        return await request.app.state.analytics_client.reserve(str(account_id), format(body.amount, "f"), body.note, request_id)
    except AnalyticsClientError as exc:
        _refused(exc, "reserve rejected: check that the amount does not exceed the account value")


@router.post("/market/paper-accounts/{account_id}/withdrawals", response_model=dict[str, Any], status_code=201)
async def record_withdrawal(account_id: uuid.UUID, body: WithdrawalIn, request: Request, request_id: RequestIdDep,
                            idempotency_key: Annotated[str | None, Header(max_length=200)] = None):
    """CEO가 실제로 출금했다고 알린 금액을 모의 계좌에 기록한다. 돈을 옮기지는 않는다. 화면 로그인으로는 쓸 수 없다."""
    amount = None if body.amount is None else format(body.amount, "f")
    try:
        return await request.app.state.analytics_client.withdraw(str(account_id), amount, body.note, idempotency_key, request_id)
    except AnalyticsClientError as exc:
        _refused(exc, "withdrawal rejected: the amount must be covered by cash and leave something in the account")


@router.post("/market/paper-accounts/{account_id}/deposits", response_model=dict[str, Any], status_code=201)
async def record_deposit(account_id: uuid.UUID, body: DepositIn, request: Request, request_id: RequestIdDep,
                         idempotency_key: Annotated[str | None, Header(max_length=200)] = None):
    """CEO가 더 넣었다고 알린 돈을 모의 계좌에 기록한다. 화면 로그인으로는 쓸 수 없다."""
    try:
        return await request.app.state.analytics_client.deposit(str(account_id), format(body.amount, "f"), body.note, idempotency_key,
                                                                request_id)
    except AnalyticsClientError as exc:
        _refused(exc, "deposit rejected")


@router.get("/market/paper-accounts/{account_id}/equity", response_model=dict[str, Any])
async def equity(account_id: uuid.UUID, request: Request, request_id: RequestIdDep):
    return await _fetch(request, request_id, f"/api/v1/paper/accounts/{account_id}/equity")


@router.get("/market/paper-accounts/{account_id}/orders", response_model=list[dict[str, Any]])
async def orders(account_id: uuid.UUID, request: Request, request_id: RequestIdDep, limit: Limit = 50):
    return await _fetch(request, request_id, f"/api/v1/paper/accounts/{account_id}/orders", limit=limit)


@router.get("/market/paper-accounts/{account_id}/cash-flows", response_model=list[dict[str, Any]])
async def paper_cash_flows(account_id: uuid.UUID, request: Request, request_id: RequestIdDep, limit: Limit = 50):
    """모의 계좌에 넣고 뺀 돈의 기록 (최근부터)."""
    return await _fetch(request, request_id, f"/api/v1/paper/accounts/{account_id}/cash-flows", limit=limit)


@router.get("/market/paper-accounts/{account_id}/selections", response_model=list[dict[str, Any]])
async def paper_selections(account_id: uuid.UUID, request: Request, request_id: RequestIdDep):
    """전 종목 규칙 계좌가 달마다 고른 종목과 피한 종목의 이후 수익률 비교."""
    return await _fetch(request, request_id, f"/api/v1/paper/accounts/{account_id}/selections")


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
async def news(request: Request, request_id: RequestIdDep, settings: SettingsDep, limit: Limit = 50, held: bool = False):
    """held=true면 모의 계좌가 보유했거나 매수를 기다리는 종목의 글만."""
    return await _fetch(request, request_id, "/api/v1/news", limit=limit, held=str(held).lower(),
                        include_synthetic=str(settings.allow_synthetic_market_data).lower())


@router.get("/market/jobs", response_model=list[dict[str, Any]])
async def jobs(request: Request, request_id: RequestIdDep, limit: Limit = 50,
               kind: Annotated[str | None, Query(max_length=40, pattern=r"^[a-z_]+$")] = None,
               status: Literal["queued", "running", "succeeded", "failed", "cancelled"] | None = None):
    """수집·분석 작업 목록. kind와 status로 좁힐 수 있다(예: 끝난 규칙 조합 비교)."""
    extra = {key: value for key, value in (("kind", kind), ("status", status)) if value}
    return await _fetch(request, request_id, "/api/v1/jobs", limit=limit, **extra)


@router.get("/market/pattern-studies", response_model=list[dict[str, Any]])
async def pattern_studies(request: Request, request_id: RequestIdDep, limit: Limit = 20):
    """조건별 모의 매매 연구 목록 (최근부터)."""
    return await _fetch(request, request_id, "/api/v1/pattern-studies", limit=limit)


@router.get("/market/pattern-studies/{study_id}", response_model=dict[str, Any])
async def pattern_study(study_id: uuid.UUID, request: Request, request_id: RequestIdDep):
    return await _fetch(request, request_id, f"/api/v1/pattern-studies/{study_id}")


@router.get("/market/issue-playbooks", response_model=list[dict[str, Any]])
async def issue_playbooks(request: Request, request_id: RequestIdDep, limit: Annotated[int, Query(ge=1, le=20)] = 1):
    """이슈별 대응표 (최근부터): 어떤 이슈가 나면 어떻게 사고파는 것이 과거에 나았는지."""
    return await _fetch(request, request_id, "/api/v1/issue-playbooks", limit=limit)


@router.get("/market/job-schedules", response_model=list[dict[str, Any]])
async def job_schedules(request: Request, request_id: RequestIdDep):
    """자동 수집·분석 일정 목록 (켜짐 여부, 다음·마지막 실행 시각)."""
    return await _fetch(request, request_id, "/api/v1/job-schedules")


@router.get("/market/data-status", response_model=list[dict[str, Any]])
async def data_status(request: Request, request_id: RequestIdDep, settings: SettingsDep):
    """출처별 시세가 어디까지 들어왔는지. 합성 자료는 허용한 환경에서만 보여 준다."""
    rows = await _fetch(request, request_id, "/api/v1/data-status")
    return [r for r in rows if settings.allow_synthetic_market_data or not r["synthetic"]]


@router.get("/market/data-quality", response_model=dict[str, Any])
async def data_quality(request: Request, request_id: RequestIdDep):
    """최근 거래일의 전 종목 시세가 틀리게 들어왔는지 점검한 결과."""
    return await _fetch(request, request_id, "/api/v1/data-quality")


@router.get("/market/minute-bars", response_model=list[dict[str, Any]])
async def minute_bars(request: Request, request_id: RequestIdDep, settings: SettingsDep):
    """1분 시세가 며칠 치 쌓였는지. 단타 규칙은 이 날 수만큼만 검증할 수 있다."""
    rows = await _fetch(request, request_id, "/api/v1/minute-bars")
    return [r for r in rows if settings.allow_synthetic_market_data or r["source"] != "fixture-synthetic"]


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
    async with session_factory()() as session:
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
