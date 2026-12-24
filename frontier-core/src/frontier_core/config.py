"""환경변수 기반 설정: DB URL, AI 공급자, 연동 서비스 URL, worker·일정, 이벤트 처리, 실거래 차단 플래그."""

from datetime import date
from functools import lru_cache
from typing import Annotated, Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(extra="ignore")

    database_url: str = "postgresql://dev:dev@localhost:5432/dev"
    app_env: str = "local"
    # 내부 API 인증: 이 서비스가 받는 토큰. AUTH_DISABLED=true는 단독 개발·테스트 전용.
    api_token: str = ""
    auth_disabled: bool = False
    # CEO 화면 로그인 비밀번호(16자 이상, 비어 있으면 로그인 불가)와 로그인 유지 시간
    ceo_password: str = ""
    session_hours: int = 12
    # HTTPS로 제공할 때 true (http에서는 쿠키가 전송되지 않는다)
    session_cookie_secure: bool = False
    # 다른 서비스를 호출할 때 보내는 토큰
    memory_api_token: str = ""
    analytics_api_token: str = ""
    # 승인 전에는 mock만 허용한다. 실제 공급자는 이용 조건·비용 확인 후 사용자 승인으로 추가.
    ai_provider: Literal["mock"] = "mock"
    memory_url: str = "http://memory:8000"
    analytics_url: str = "http://analytics:8000"
    # 모의 주문 서비스(선택). 주소가 비어 있으면 execution 모드 판단을 승인·실행할 수 없다
    execution_url: str = ""
    execution_api_token: str = ""
    http_timeout_seconds: float = 5.0
    # 대화 컨텍스트에 넣을 최근 메시지 수 (L1 계층).
    context_recent_messages: int = 20
    # 대화 시 memory 서비스에서 관련 기억을 검색해 프롬프트에 넣을지 여부와 개수.
    memory_context_enabled: bool = True
    memory_context_limit: int = 5
    # worker: 할 일이 없을 때 대기 시간(초), 정기 일정 실행 여부
    worker_poll_seconds: float = 2.0
    scheduler_enabled: bool = True
    # 성공한 업무 결과를 memory 기억 후보로 등록 (학습 루프 1단계)
    memory_learning_enabled: bool = True
    # dev가 아닌 기억 후보마다 리스크 관리자 검증 업무 생성 (학습 루프 2단계)
    memory_review_tasks_enabled: bool = True
    # analytics에서 온 합성(가짜) 데이터 이벤트로도 업무를 만들지 여부. 운영 서버에서는 false.
    process_synthetic_events: bool = True
    # 투자 판단 시 analytics Market Context에 합성(가짜) 데이터를 포함할지 여부. 운영 서버에서는 false.
    allow_synthetic_market_data: bool = True
    # analytics replay(과거 구간 재생) 이벤트로 업무를 만들지 여부
    process_replay_events: bool = True
    # 업무 실행 시 memory에서 관련 기억을 찾아 프롬프트에 넣을 개수 (0이면 끔)
    task_memory_context_limit: int = 5
    # 업무 실행 시 참고 자료로 붙일 문서 청크·지식 그래프 관계 최대 개수 (0이면 끔)
    task_document_context_limit: int = 3
    task_relation_context_limit: int = 10
    # 업무에 적힌 종목 중 시세·재무를 참고 자료로 붙일 최대 종목 수 (0이면 끔)
    task_market_context_limit: int = 3
    # 기간이 지난 투자 판단 평가와 대기 중인 모의 주문 확인 주기(초). 0이면 worker가 실행하지 않는다.
    decision_evaluation_interval_seconds: int = 3600
    # 모델 이름 → 학습 종료일. 과거 재생 판단이 종료일 이전이면 참고용으로 표시한다 (예: {"model-a": "2026-03-31"})
    ai_model_cutoffs: dict[str, date] = {}
    # 판단을 며칠 뒤 결과로 복기할지. 평가 기간(7·30) 중 하나, 0이면 복기하지 않는다
    retrospective_horizon_days: int = 30
    # Telegram 봇(별도 프로세스 전용): 토큰, 허용할 사용자 숫자 ID 한 명, 조회할 core 주소
    telegram_bot_token: SecretStr = SecretStr("")
    telegram_allowed_user_id: str = ""
    core_url: str = "http://core:8000"
    # 새 알림 확인 주기(초)와 매일 보고를 보낼 한국 시각(HH:MM). 시각이 비어 있으면 보고를 보내지 않는다
    telegram_poll_seconds: Annotated[float, Field(gt=0)] = 60.0
    telegram_report_time: Annotated[str, Field(pattern=r"^(([01]\d|2[0-3]):[0-5]\d)?$")] = ""
    live_trading_enabled: bool = False

    @field_validator("retrospective_horizon_days")
    @classmethod
    def _horizon_must_be_evaluated(cls, value: int) -> int:
        if value not in (0, 7, 30):
            raise ValueError("RETROSPECTIVE_HORIZON_DAYS must be 0, 7 or 30")
        return value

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
