"""환경변수 기반 설정: DB URL, AI 공급자, 연동 서비스 URL, worker·일정, 이벤트 처리, 실거래 차단 플래그."""

from functools import lru_cache
from typing import Literal

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(extra="ignore")

    database_url: str = "postgresql://dev:dev@localhost:5432/dev"
    app_env: str = "local"
    # 승인 전에는 mock만 허용한다. 실제 공급자는 이용 조건·비용 확인 후 사용자 승인으로 추가.
    ai_provider: Literal["mock"] = "mock"
    memory_url: str = "http://memory:8000"
    analytics_url: str = "http://analytics:8000"
    http_timeout_seconds: float = 5.0
    # 대화 컨텍스트에 넣을 최근 메시지 수 (L1 계층).
    context_recent_messages: int = 20
    # 대화 시 memory 서비스에서 관련 기억을 검색해 프롬프트에 넣을지 여부와 개수.
    memory_context_enabled: bool = True
    memory_context_limit: int = 5
    # worker: 할 일이 없을 때 대기 시간(초), 정기 일정 실행 여부
    worker_poll_seconds: float = 2.0
    scheduler_enabled: bool = True
    # analytics에서 온 합성(가짜) 데이터 이벤트로도 업무를 만들지 여부. 운영 서버에서는 false.
    process_synthetic_events: bool = True
    # 투자 판단 시 analytics Market Context에 합성(가짜) 데이터를 포함할지 여부. 운영 서버에서는 false.
    allow_synthetic_market_data: bool = True
    live_trading_enabled: bool = False

    @field_validator("live_trading_enabled")
    @classmethod
    def _live_trading_must_stay_off(cls, value: bool) -> bool:
        # 실거래는 execution 서비스 검증과 사용자 승인 전까지 환경변수로 켤 수 없다.
        if value:
            raise ValueError("LIVE_TRADING_ENABLED=true is not allowed in frontier-core")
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
