"""환경변수 기반 설정: DB URL, 실행 환경, 합성(fixture) 데이터 허용, 이벤트 감지 임계값, outbox 전달, 장기 작업 worker,
실제 데이터 공급자 키, 실거래 차단 플래그."""

from decimal import Decimal
from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(extra="ignore")

    database_url: str = "postgresql://dev:dev@localhost:5432/dev"
    app_env: str = "local"
    # 내부 API 인증: 이 서비스가 받는 토큰. AUTH_DISABLED=true는 단독 개발·테스트 전용.
    api_token: str = ""
    auth_disabled: bool = False
    # outbox가 core를 호출할 때 보내는 토큰
    core_api_token: str = ""
    # 합성 데이터 공급자(fixture) 사용 허용. 운영(APP_ENV=prod)에서는 false로 둔다.
    allow_synthetic_providers: bool = True
    # 이벤트 감지 (수집 후 자동 실행) 및 임계값 — 과거 데이터 검증 후 조정
    event_detection_enabled: bool = True
    event_price_jump: Decimal = Decimal("0.08")
    event_volume_multiple: Decimal = Decimal("3")
    event_volume_window: int = 20
    # outbox → core 전달
    core_url: str = "http://core:8000"
    http_timeout_seconds: float = 5.0
    outbox_batch_size: int = 50
    outbox_poll_seconds: float = 2.0
    # 장기 작업 worker: 임대 시간(실행 중 자동 연장)과 대기열 확인 간격
    job_lease_seconds: int = Field(default=120, ge=10)
    job_poll_seconds: float = 2.0
    # 실제 데이터 공급자 (비어 있으면 사용 안 함). SecretStr이라 로그·repr에 값이 나오지 않는다.
    kis_app_key: SecretStr = SecretStr("")
    kis_app_secret: SecretStr = SecretStr("")
    # 발급받은 앱키의 종류: paper(모의투자) | real(실전). 어느 쪽이든 시세 조회만 한다.
    kis_env: Literal["paper", "real"] = "paper"
    opendart_api_key: SecretStr = SecretStr("")
    # 금융위원회 전 종목 시세 (공공데이터포털, 무료)
    data_go_kr_api_key: SecretStr = SecretStr("")
    # 경제지표: 한국은행 ECOS, 미국 FRED (둘 다 무료)
    ecos_api_key: SecretStr = SecretStr("")
    fred_api_key: SecretStr = SecretStr("")
    # SEC가 요구하는 호출자 이름과 연락 이메일 (예: "Hong Gildong hong@example.com"). 비어 있으면 SEC를 호출하지 않는다.
    sec_user_agent: str = ""
    # "이름=주소,이름=주소"
    news_rss_feeds: str = ""
    live_trading_enabled: bool = False

    @field_validator("live_trading_enabled")
    @classmethod
    def _live_trading_must_stay_off(cls, value: bool) -> bool:
        # analytics는 모의 체결만 다룬다. 실거래 플래그는 켤 수 없다.
        if value:
            raise ValueError("LIVE_TRADING_ENABLED=true is not allowed in frontier-analytics")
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


def event_thresholds(settings: Settings):
    """설정값으로 이벤트 감지 임계값 객체를 만든다."""
    from frontier_analytics.events.detector import Thresholds

    return Thresholds(
        price_jump=settings.event_price_jump,
        volume_multiple=settings.event_volume_multiple,
        volume_window=settings.event_volume_window,
    )
