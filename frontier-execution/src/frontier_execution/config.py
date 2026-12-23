"""환경변수 기반 설정: DB URL, 내부 인증, analytics 조회, worker 간격, 시뮬레이션 비용 가정, 실거래 차단 플래그."""

from decimal import Decimal
from functools import lru_cache

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(extra="ignore")

    database_url: str = "postgresql://dev:dev@localhost:5432/dev"
    app_env: str = "local"
    # 내부 API 인증: 이 서비스가 받는 토큰. AUTH_DISABLED=true는 단독 개발·테스트 전용.
    api_token: str = ""
    auth_disabled: bool = False
    # 시세와 거래일은 호출자의 말을 믿지 않고 analytics에서 직접 확인한다
    analytics_url: str = "http://analytics:8000"
    analytics_api_token: str = ""
    http_timeout_seconds: float = 5.0
    # 주문 결과를 core에 알린다
    core_url: str = "http://core:8000"
    core_api_token: str = ""
    outbox_poll_seconds: float = 1.0
    # 합성(가짜) 시세로 주문을 검증해도 되는지. 개발·시험 전용이며 계좌에도 따로 허용해야 한다
    allow_synthetic_quotes: bool = False
    # worker: 반복 간격, 계좌 대조 간격, 전송 결과를 모르는 주문을 기다리는 시간
    worker_poll_seconds: float = 1.0
    reconcile_interval_seconds: float = 60.0
    submit_grace_seconds: float = 30.0
    # 접수 후 이 시간 안에 전송하지 못한 주문은 검증 결과가 낡았다고 보고 취소한다
    accept_ttl_seconds: float = 60.0
    # 시뮬레이션 증권사의 비용 가정 (analytics 모의투자 기본값과 같은 값)
    sim_commission_bps: Decimal = Decimal("1.5")
    sim_slippage_bps: Decimal = Decimal("5")
    sim_sell_tax_bps: Decimal = Decimal("18")
    # 한 계좌가 한 종목에서 하루에 체결할 수 있는 수량 / 20일 평균 거래량. 검증하지 않은 초기 가정이다
    sim_max_volume_ratio: Decimal = Field(default=Decimal("0.1"), gt=0, le=1)
    live_trading_enabled: bool = False

    @field_validator("live_trading_enabled")
    @classmethod
    def _live_trading_must_stay_off(cls, value: bool) -> bool:
        # 실제 주문은 구현되어 있지 않다. 환경변수만으로 켤 수 없다.
        if value:
            raise ValueError("LIVE_TRADING_ENABLED=true is not allowed: live execution is not implemented")
        return value

    @property
    def sqlalchemy_url(self) -> str:
        for prefix in ("postgresql://", "postgres://"):
            if self.database_url.startswith(prefix):
                return "postgresql+psycopg://" + self.database_url[len(prefix):]
        return self.database_url


@lru_cache
def get_settings() -> Settings:
    return Settings()
