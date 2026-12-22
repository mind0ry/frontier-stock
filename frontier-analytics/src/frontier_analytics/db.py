"""SQLAlchemy 엔진·세션 생성 및 FastAPI 의존성(get_session)."""

from collections.abc import Iterator
from functools import lru_cache

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

from frontier_analytics.config import get_settings


@lru_cache
def get_engine() -> Engine:
    # DB가 응답하지 않을 때 요청(/ready, /metrics 포함)이 끝없이 기다리지 않도록 연결 시간을 제한한다
    return create_engine(get_settings().sqlalchemy_url, pool_pre_ping=True, connect_args={"connect_timeout": 3})


@lru_cache
def _session_factory() -> sessionmaker[Session]:
    return sessionmaker(bind=get_engine(), expire_on_commit=False)


def get_session() -> Iterator[Session]:
    with _session_factory()() as session:
        yield session
