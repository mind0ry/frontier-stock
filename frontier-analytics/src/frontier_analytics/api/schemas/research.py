"""전략 연구 스키마: 전략 이름, 비용, 백테스트·워크포워드·다종목, 조건별 모의 매매 연구."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from frontier_analytics.api.schemas.common import DecimalStr


StrategyName = Literal["sma_cross", "buy_and_hold", "momentum", "mean_reversion", "capital_raise_pause"]


# market_pick은 전 종목에서 스스로 고르므로 모의 계좌에서만 쓴다
AccountStrategyName = Literal[StrategyName, "market_pick"]


class CostsIn(BaseModel):
    commission_bps: Decimal = Field(default=Decimal("1.5"), ge=0, le=100)
    slippage_bps: Decimal = Field(default=Decimal("5"), ge=0, le=500)
    sell_tax_bps: Decimal = Field(default=Decimal("18"), ge=0, le=100)
    # 하루 거래량 중 체결할 수 있는 최대 비율. null이면 제한하지 않는다
    max_volume_ratio: Decimal | None = Field(default=Decimal("0.1"), gt=0, le=1)


class BacktestRequest(BaseModel):
    instrument_id: str = Field(min_length=1, max_length=40)
    strategy: StrategyName
    params: dict[str, Any] = Field(default_factory=dict)
    start: date
    end: date
    data_source: str = Field(min_length=1, max_length=50)
    # MASTER_PROMPT 초기 자본 가정(10만원). 통화는 종목 통화를 따른다.
    initial_cash: Decimal = Field(default=Decimal("100000"), gt=0)
    costs: CostsIn = Field(default_factory=CostsIn)

    @model_validator(mode="after")
    def _range(self):
        if self.end <= self.start:
            raise ValueError("end must be after start")
        return self


class WalkForwardRequest(BaseModel):
    instrument_id: str = Field(min_length=1, max_length=40)
    strategy: Literal["sma_cross", "momentum", "mean_reversion", "capital_raise_pause"]
    # 파라미터 후보 목록 (곱집합, 최대 50조합). 예: {"short_window": [10, 20], "long_window": [50, 100]}
    param_grid: dict[str, list[Any]]
    start: date
    end: date
    data_source: str = Field(min_length=1, max_length=50)
    train_bars: int = Field(default=252, ge=20, le=2520)
    test_bars: int = Field(default=63, ge=5, le=1260)
    objective: Literal["sharpe", "total_return"] = "sharpe"
    initial_cash: Decimal = Field(default=Decimal("100000"), gt=0)
    costs: CostsIn = Field(default_factory=CostsIn)


class PortfolioBacktestRequest(BaseModel):
    instrument_ids: list[str] = Field(min_length=2, max_length=30)
    strategy: StrategyName
    params: dict[str, Any] = Field(default_factory=dict)
    start: date
    end: date
    data_source: str = Field(min_length=1, max_length=50)
    initial_cash: Decimal = Field(default=Decimal("10000000"), gt=0)
    rebalance_every: int = Field(default=5, ge=1, le=252)
    costs: CostsIn = Field(default_factory=CostsIn)

    @model_validator(mode="after")
    def _rules(self):
        if self.end <= self.start:
            raise ValueError("end must be after start")
        if len(set(self.instrument_ids)) != len(self.instrument_ids):
            raise ValueError("instrument_ids must be unique")
        return self


class BacktestOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    kind: str
    strategy: str
    strategy_version: str
    params: dict[str, Any]
    instrument_id: str
    start: date
    end: date
    data_source: str
    synthetic: bool
    initial_cash: DecimalStr
    costs: dict[str, Any]
    status: str
    metrics: dict[str, Any]
    benchmark_metrics: dict[str, Any]
    equity: list[Any]
    trades: list[Any]
    error: str | None
    created_at: datetime
    finished_at: datetime | None


class PatternStudyRequest(BaseModel):
    """전 종목 조건별 모의 매매 연구 입력."""

    data_source: str = Field(default="data_go_kr", min_length=1, max_length=50)
    horizons: list[Annotated[int, Field(ge=1, le=60)]] = Field(default=[5, 20], min_length=1, max_length=4)
    split_date: date | None = Field(default=None, description="이 날부터를 확인 기간으로 쓴다. 비우면 앞 60%에서 찾고 뒤 40%에서 확인")


class PatternStudySummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    data_source: str
    synthetic: bool
    params: dict[str, Any]
    summary: dict[str, Any]
    created_at: datetime


class PatternStudyOut(PatternStudySummary):
    results: list[dict[str, Any]]
