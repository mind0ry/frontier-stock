"""Alembic 실행 환경. 앱 설정의 DB URL(동기 psycopg 엔진)과 전체 모델 메타데이터로 마이그레이션을 실행한다."""

import pathlib
import sys

from alembic import context
from sqlalchemy import create_engine

# alembic CLI를 앱 루트에서 실행할 때도 src 패키지를 import할 수 있게 한다.
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

from frontier_analytics.config import get_settings  # noqa: E402
from frontier_analytics.storage.models import Base  # noqa: E402

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    context.configure(url=get_settings().sqlalchemy_url, target_metadata=target_metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    engine = create_engine(get_settings().sqlalchemy_url)
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
