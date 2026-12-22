"""판단 평가 API 응답 스키마: 평가 1건, 실행 결과, 직원·검토자별 집계."""

import uuid
from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict


class EvaluationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    decision_id: uuid.UUID
    horizon_days: int
    status: str
    base_close: Decimal | None
    base_date: date | None
    eval_close: Decimal | None
    eval_date: date | None
    price_return: Decimal | None
    benchmark_id: str | None
    market_return: Decimal | None
    hit: bool | None
    data_source: str | None
    synthetic: bool
    note: str | None
    created_at: datetime


class EvaluationRunOut(BaseModel):
    evaluated: int
    no_data: int
    pending: int


class EmployeeSummary(BaseModel):
    employee_id: str
    horizon_days: int
    evaluated: int
    directional: int
    hit_rate: float | None
    avg_directional_return: float | None
    # 시장 기준 ETF와 비교할 수 있었던 방향 판단 수와, 시장보다 얼마나 나았는지 평균
    market_compared: int
    avg_directional_excess_return: float | None
    brier_score: float | None


class ReviewerSummary(BaseModel):
    reviewer_id: str
    horizon_days: int
    approved: int
    approved_avg_directional_return: float | None
    rejected: int
    rejected_avg_directional_return: float | None


class SummaryOut(BaseModel):
    employees: list[EmployeeSummary]
    reviewers: list[ReviewerSummary]
