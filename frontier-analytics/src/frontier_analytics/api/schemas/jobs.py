"""장기 작업 스키마: 작업 종류, 일일 파이프라인, 작업 등록·조회, 정기 일정."""

import uuid
from datetime import datetime
from typing import Annotated, Any, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from frontier_analytics.instruments.calendar import CALENDAR_TIMEZONE


JobKindName = Literal[
    "ingest_instruments", "ingest_daily_bars", "backtest", "walk_forward", "portfolio_backtest", "replay", "run_strategy",
    "daily_pipeline", "ingest_news", "ingest_financials", "ingest_macro", "replay_strategy_comparison",
    "ingest_market_bars", "ingest_listed_shares", "pattern_study", "pick_backtest", "issue_playbook",
    "ingest_minute_bars", "day_trade_backtest",
]


class DailyPipelineRequest(BaseModel):
    """일일 파이프라인 입력. instrument_ids가 비면 대상 전략 계좌들의 종목을 수집한다."""

    provider: str = Field(min_length=1, max_length=50)
    instrument_ids: list[str] = Field(default_factory=list, max_length=200)
    lookback_days: int = Field(default=10, ge=1, le=366)
    run_strategies: bool = True


class JobCreate(BaseModel):
    kind: JobKindName
    params: dict[str, Any] = Field(description=(
        "ingest_news에서 provider=opendart와 start/end를 함께 주면 과거 공시를 수집한다. "
        "replay_strategy_comparison 입력은 ReplayStrategyComparisonRequest와 같다."
    ))


class JobSchedulePut(BaseModel):
    # 매번 같은 입력으로 다시 실행해도 의미가 있는 작업만 일정으로 등록한다
    kind: Literal["daily_pipeline", "ingest_instruments", "ingest_news", "ingest_financials", "ingest_macro", "run_strategy",
                  "ingest_market_bars"]
    params: dict[str, Any]
    weekdays: list[Annotated[int, Field(ge=0, le=6)]] = Field(default=[0, 1, 2, 3, 4], min_length=1)
    local_time: str = Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    timezone: str = Field(default="Asia/Seoul", max_length=50)
    # 지정하면 휴장일을 건너뛴다. 날짜 기준이 어긋나지 않게 timezone은 거래소 현지 시간대여야 한다
    calendar: Literal["XKRX", "XNYS"] | None = None
    # 둘 다 주면 그날 local_time부터 until_time까지 repeat_minutes마다 실행한다 (예: 장중 공시 수집)
    repeat_minutes: int | None = Field(default=None, ge=5, le=240)
    until_time: str | None = Field(default=None, pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    enabled: bool = False

    @field_validator("timezone")
    @classmethod
    def _known_timezone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError, OSError) as exc:
            raise ValueError(f"unknown timezone {value}") from exc
        return value

    @model_validator(mode="after")
    def _repeat_window(self):
        if (self.repeat_minutes is None) != (self.until_time is None):
            raise ValueError("repeat_minutes and until_time must be given together")
        if self.until_time is not None and self.until_time <= self.local_time:
            raise ValueError("until_time must be later than local_time")
        return self

    @model_validator(mode="after")
    def _calendar_matches(self):
        if self.calendar is not None:
            if self.timezone != CALENDAR_TIMEZONE[self.calendar]:
                raise ValueError(f"calendar {self.calendar} requires timezone {CALENDAR_TIMEZONE[self.calendar]}")
            if not set(self.weekdays) & set(range(5)):
                raise ValueError("calendar requires at least one weekday (0..4)")
        return self


class JobScheduleOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    kind: str
    params: dict[str, Any]
    weekdays: list[int]
    local_time: str
    timezone: str
    calendar: str | None = None
    repeat_minutes: int | None = None
    until_time: str | None = None
    enabled: bool
    next_run_at: datetime | None
    last_run_at: datetime | None


class JobOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    kind: JobKindName
    params: dict[str, Any]
    status: str
    attempts: int
    max_attempts: int
    run_after: datetime
    result: dict[str, Any] | None
    error: str | None
    trace_id: str | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
