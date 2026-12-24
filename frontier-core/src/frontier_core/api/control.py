"""CEO 화면의 제어 API (`/api/v1/control`): 알림 설정, 자동 수집 일정 켜고 끄기, 수집·연구 지금 실행, 전 종목 모의 계좌 만들기,
출금 예정·입출금 기록, 제어 기록 조회.

화면 로그인으로 바꿀 수 있는 것은 이 경로뿐이다(security.py).
실제 주문, 투자 판단의 승인·실행, 위험 정책, AI 공급자 설정은 여기에 두지 않는다.
모의 계좌와 수집·연구만 다루며, 바꾼 것은 모두 control_log에 남긴다.
실행할 수 있는 작업과 그 입력은 고정돼 있어 임의의 요청을 전달하지 않는다.
"""

import uuid
from datetime import datetime, timezone
from decimal import Decimal
from typing import Annotated, Any, Literal, NoReturn

from fastapi import APIRouter, Path, Query, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator

from frontier_core import session as web_session
from frontier_core.api.deps import RequestIdDep, SessionDep, SettingsDep
from frontier_core.clients.analytics import AnalyticsClientError
from frontier_core.control import service
from frontier_core.errors import DomainError, NotFound, UpstreamError, to_http

router = APIRouter(prefix="/api/v1/control", tags=["control"])

# 화면에서 바로 실행할 수 있는 작업: 이름 → (analytics 작업 종류, 고정 입력, 화면 설명)
JOBS: dict[str, tuple[str, dict[str, Any], str]] = {
    "market_bars": ("ingest_market_bars", {}, "국내 전 종목 시세 받기 (마지막 날 다음부터)"),
    "disclosures": ("ingest_news", {"provider": "opendart", "lookback_days": 0}, "오늘 공시 받기"),
    "listed_shares": ("ingest_listed_shares", {}, "상장주식수 과거분 채우기"),
    "pattern_study": ("pattern_study", {"horizons": [5, 20, 60]}, "조건 연구 실행"),
    "issue_playbook": ("issue_playbook", {}, "이슈와 전 종목 조건 다시 배우기"),
    "pick_backtest": ("pick_backtest", {"split_date": "2024-02-29"}, "규칙 조합 비교 실행"),
    "minute_bars": ("ingest_minute_bars", {}, "오늘 1분 시세 받기 (단타 계좌도 함께 돈다)"),
    "day_trade_backtest": ("day_trade_backtest", {}, "단타 규칙 검증 실행"),
}
# 전 종목 규칙 계좌의 규칙 묶음
PRESETS: dict[str, dict[str, Any]] = {"rules": {}, "baseline": {"avoid": []}, "rest_in_downtrend": {"cash_in_downtrend": True}}
# 단타 계좌: 위험 한도는 analytics의 기본값(거래당 0.3%, 하루 1%, 한 달 5%)을 그대로 쓴다. 화면에서는 바꿀 수 없다
DAY_TRADE = "day_trade"
# 한 계좌를 이슈 매매·단타·전 종목 규칙으로 나눈 계좌. 시장 ETF는 쓰지 않는다(사용자 결정).
# 비율의 한도(단타 30%, 현금 5% 이상)는 analytics가 검사한다
MIX = "mix"
Weights = dict[Literal["market_pick", "day_trade", "issue"], Annotated[int, Field(ge=0, le=95)]]
Amount = Annotated[Decimal, Field(max_digits=18, decimal_places=2)]


class NotificationsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # 끌 알림 종류
    muted: list[str] = Field(default_factory=list, max_length=len(service.ALERTS))
    daily_report: bool = True
    weekly_report: bool = True

    @field_validator("muted")
    @classmethod
    def _known(cls, value: list[str]) -> list[str]:
        if unknown := set(value) - set(service.ALERTS):
            raise ValueError(f"unknown alert kinds: {', '.join(sorted(unknown))}")
        return sorted(set(value))


class NotificationsOut(NotificationsIn):
    # 알림 종류 → 설명
    alerts: dict[str, str]


class EnabledIn(BaseModel):
    enabled: bool


class JobIn(BaseModel):
    name: Literal["market_bars", "disclosures", "listed_shares", "pattern_study", "pick_backtest"]


class AccountIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    initial_cash: Annotated[Decimal, Field(gt=0, max_digits=18, decimal_places=2)]
    preset: Literal["rules", "baseline", "rest_in_downtrend", "day_trade", "mix"] = "rules"
    # mix 계좌의 투자방식별 비율(%). 비우면 analytics의 기본값
    weights: Weights | None = None
    size: int = Field(default=20, ge=5, le=50)


class AllocationIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    weights: Weights


class AmountIn(BaseModel):
    amount: Annotated[Amount, Field(ge=0)]


class CashIn(BaseModel):
    # 출금 기록에서 비우면 출금 예정 금액 전부
    amount: Annotated[Amount, Field(gt=0)] | None = None


class LogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    actor: str
    action: str
    detail: dict[str, Any]
    created_at: datetime


def _actor(request: Request, settings: SettingsDep) -> str:
    cookie = request.cookies.get(web_session.COOKIE)
    return "web" if "authorization" not in request.headers and web_session.is_valid(cookie, settings) else "service"


def _failed(exc: AnalyticsClientError, what: str) -> NoReturn:
    if exc.status_code == 404:
        raise to_http(NotFound(f"{what} not found"))
    if exc.status_code in (400, 409, 422):
        raise to_http(DomainError(f"{what} rejected by analytics"))
    raise to_http(UpstreamError(f"analytics unavailable: {exc}"))


@router.get("/notifications", response_model=NotificationsOut)
async def get_notifications(session: SessionDep):
    """Telegram 봇이 보낼 알림 종류. 봇도 이 값을 읽는다."""
    return {**await service.get_notifications(session), "alerts": service.ALERTS}


@router.put("/notifications", response_model=NotificationsOut)
async def put_notifications(body: NotificationsIn, request: Request, session: SessionDep, settings: SettingsDep):
    return {**await service.set_notifications(session, body.model_dump(), _actor(request, settings)), "alerts": service.ALERTS}


@router.get("/options", response_model=dict[str, Any])
async def options():
    """화면에 보여 줄 선택지: 지금 실행할 수 있는 작업과 계좌 규칙 묶음."""
    return {"jobs": {name: text for name, (_, _, text) in JOBS.items()}, "presets": [*PRESETS, DAY_TRADE, MIX]}


@router.post("/schedules/{schedule_id}", response_model=dict[str, Any])
async def set_schedule(schedule_id: Annotated[str, Path(max_length=50, pattern=r"^[a-z0-9][a-z0-9_-]*$")], body: EnabledIn,
                       request: Request, session: SessionDep, settings: SettingsDep, request_id: RequestIdDep):
    """이미 등록된 자동 일정을 켜거나 끈다. 시각이나 하는 일은 바꾸지 않는다."""
    client = request.app.state.analytics_client
    try:
        found = next((s for s in await client.get("/api/v1/job-schedules", request_id) if s["id"] == schedule_id), None)
        if found is None:
            raise to_http(NotFound("schedule not found"))
        fields = ("kind", "params", "weekdays", "local_time", "timezone", "calendar", "repeat_minutes", "until_time")
        kept = {key: found[key] for key in fields if key in found}
        saved = await client.send("PUT", f"/api/v1/job-schedules/{schedule_id}", {**kept, "enabled": body.enabled}, request_id)
    except AnalyticsClientError as exc:
        _failed(exc, "schedule")
    await service.record(session, _actor(request, settings), "schedule", {"id": schedule_id, "enabled": body.enabled})
    await session.commit()
    return saved


@router.post("/jobs", response_model=dict[str, Any], status_code=202)
async def run_job(body: JobIn, request: Request, session: SessionDep, settings: SettingsDep, request_id: RequestIdDep):
    """정해 둔 수집·연구 작업을 지금 큐에 넣는다. 같은 작업을 1분 안에 다시 누르면 한 번만 실행된다."""
    kind, params, _ = JOBS[body.name]
    key = f"control:{body.name}:{datetime.now(timezone.utc):%Y%m%d%H%M}"
    try:
        job = await request.app.state.analytics_client.send("POST", "/api/v1/jobs", {"kind": kind, "params": params}, request_id, key)
    except AnalyticsClientError as exc:
        _failed(exc, "job")
    await service.record(session, _actor(request, settings), "job", {"name": body.name, "job_id": job["id"]})
    await session.commit()
    return job


@router.post("/accounts", response_model=dict[str, Any], status_code=201)
async def create_account(body: AccountIn, request: Request, session: SessionDep, settings: SettingsDep, request_id: RequestIdDep):
    """모의 계좌를 만든다(가상 자금). 종목은 계좌가 스스로 고른다."""
    payload = {"name": body.name, "currency": "KRW", "initial_cash": format(body.initial_cash, "f"), "comparison_group": "quant"}
    if body.preset == DAY_TRADE:
        payload |= {"strategy": "day_trade", "strategy_params": {}}
    elif body.preset == MIX:
        payload |= {"strategy": "mix", "strategy_params": {"weights": body.weights} if body.weights else {}}
    else:
        payload |= {"strategy": "market_pick", "strategy_params": {"size": body.size, **PRESETS[body.preset]}}
    try:
        account = await request.app.state.analytics_client.send("POST", "/api/v1/paper/accounts", payload, request_id)
    except AnalyticsClientError as exc:
        _failed(exc, "account")
    await service.record(session, _actor(request, settings), "account", {"id": account["id"], "name": body.name, "preset": body.preset,
                                                                         "initial_cash": payload["initial_cash"]})
    await session.commit()
    return account


@router.post("/accounts/{account_id}/allocation", response_model=dict[str, Any])
async def set_allocation(account_id: uuid.UUID, body: AllocationIn, request: Request, session: SessionDep, settings: SettingsDep,
                         request_id: RequestIdDep):
    """모의 계좌의 투자방식별 비율을 바꾼다. 보유는 다음 시세가 들어올 때 가상 주문으로 맞춘다."""
    try:
        account = await request.app.state.analytics_client.send(
            "PUT", f"/api/v1/paper/accounts/{account_id}/allocation", {"weights": body.weights}, request_id)
    except AnalyticsClientError as exc:
        _failed(exc, "allocation")
    await service.record(session, _actor(request, settings), "allocation", {"account_id": str(account_id), "weights": body.weights})
    await session.commit()
    return account


@router.post("/accounts/{account_id}/{action}", response_model=dict[str, Any])
async def move_cash(account_id: uuid.UUID, action: Literal["reserve", "withdrawals", "deposits"], body: dict[str, Any], request: Request,
                    session: SessionDep, settings: SettingsDep, request_id: RequestIdDep):
    """모의 계좌의 출금 예정 금액(reserve, 0이면 해제), 실제로 한 출금(withdrawals)·입금(deposits)의 기록."""
    client, key = request.app.state.analytics_client, f"control:{request_id}"
    try:
        if action == "reserve":
            amount = AmountIn.model_validate(body).amount
            result = await client.reserve(str(account_id), format(amount, "f"), "화면에서 설정", request_id)
        else:
            amount = CashIn.model_validate(body).amount
            if action == "deposits" and amount is None:
                raise to_http(DomainError("deposit needs an amount"))
            text = None if amount is None else format(amount, "f")
            call = client.withdraw if action == "withdrawals" else client.deposit
            result = await call(str(account_id), text, "화면에서 기록", key, request_id)
    except AnalyticsClientError as exc:
        _failed(exc, action)
    await service.record(session, _actor(request, settings), action, {"account_id": str(account_id),
                                                                      "amount": None if amount is None else format(amount, "f")})
    await session.commit()
    return result


@router.get("/log", response_model=list[LogOut])
async def log(session: SessionDep, limit: Annotated[int, Query(ge=1, le=200)] = 50):
    """최근 제어 기록."""
    return await service.recent(session, limit)
