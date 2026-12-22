"""모든 analytics DB 모델이 상속하는 SQLAlchemy DeclarativeBase. Alembic은 이 메타데이터를 기준으로 한다."""

from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    pass
