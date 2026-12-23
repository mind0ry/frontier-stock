"""재생 비교 API 요청·응답 스키마."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class ReplayComparisonCreate(BaseModel):
    """지수·정량·AI·정량+AI 계좌를 같은 과거 구간·시세·자본으로 비교한다."""

    model_config = ConfigDict(extra="forbid")

    currency: Literal["KRW", "USD"]
    start: date
    end: date
    # analytics 일봉 출처 (예: kis, 연구용 CSV의 csv-...)
    data_source: str = Field(min_length=1, max_length=50)
    initial_cash: Decimal = Field(gt=0, max_digits=20, decimal_places=6)
    instrument_ids: list[str] = Field(min_length=1, max_length=30)
    # 정량 계좌의 규칙 전략. 정량+AI 계좌에는 이 신호를 참고 자료로 준다
    strategy: str = Field(min_length=1, max_length=50)
    params: dict[str, Any] = Field(default_factory=dict)
    allow_synthetic: bool = False
    # 판단을 시작시킬 이벤트. disclosure는 이미 수집한 중요 공시만 쓴다
    event_types: list[Literal["price_jump", "volume_spike", "disclosure"]] = Field(
        default=["price_jump", "volume_spike"], min_length=1, max_length=3)
    # 이벤트 하나마다 AI 호출이 최소 3번(분석 1, 판단 2) 든다. 넘으면 실행하지 않는다
    max_events: int = Field(default=50, ge=1, le=200)
    employee_id: str = Field(default="cio", min_length=1, max_length=50)

    @model_validator(mode="after")
    def _inputs(self):
        if self.end <= self.start:
            raise ValueError("end must be after start")
        if len(set(self.instrument_ids)) != len(self.instrument_ids):
            raise ValueError("instrument_ids must be unique")
        # 순서만 다른 요청은 같은 요청이다
        self.event_types = sorted(set(self.event_types))
        return self


class ReplayComparisonOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    status: Literal["preparing", "running", "finishing", "succeeded", "failed", "cancelled"]
    request: dict[str, Any]
    accounts: dict[str, str | None]
    # 지금까지 넣은 이벤트 수와 전체 수
    next_event: int
    events_total: int
    start_at: datetime | None
    end_at: datetime | None
    warnings: list[dict[str, Any]]
    # comparison(계좌별 성과와 AI 사용량), failures(실패한 분석·판단·주문 수)
    result: dict[str, Any] | None
    error: str | None
    created_at: datetime
    finished_at: datetime | None
