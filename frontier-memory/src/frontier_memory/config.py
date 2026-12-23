"""환경변수 기반 설정(DB URL, 임베딩 백엔드·모델 경로·다운로드 출처·스레드 수)과 임베딩 차원 상수."""

from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

# DB 컬럼 차원과 일치해야 한다 (multilingual-e5-small = 384).
EMBEDDING_DIM = 384


class Settings(BaseSettings):
    model_config = SettingsConfigDict(extra="ignore")

    database_url: str = "postgresql://dev:dev@localhost:5432/dev"
    app_env: str = "local"
    # 내부 API 인증: 이 서비스가 받는 토큰. AUTH_DISABLED=true는 단독 개발·테스트 전용.
    api_token: str = ""
    auth_disabled: bool = False
    # auto는 모델 준비가 끝나면 ONNX, 준비 전에는 개발용 hash를 선택한다.
    embedding_backend: Literal["auto", "hash", "onnx", "none"] = "auto"
    embedding_model_dir: str = "/data/models/multilingual-e5-small"
    embedding_model_base_url: str = "https://huggingface.co/Xenova/multilingual-e5-small/resolve/main"
    embedding_threads: int = 2
    # 임베딩을 미룬 문서 청크를 확인하는 간격(초). 0이면 보조 스레드를 켜지 않는다
    embedding_backfill_poll_seconds: float = 2.0

    @property
    def sqlalchemy_url(self) -> str:
        for prefix in ("postgresql://", "postgres://"):
            if self.database_url.startswith(prefix):
                return "postgresql+psycopg://" + self.database_url[len(prefix):]
        return self.database_url


@lru_cache
def get_settings() -> Settings:
    return Settings()
