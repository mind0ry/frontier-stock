"""모의 계좌에 전략의 마지막 실행 기록(strategy_state)을 추가한다. 전 종목 규칙 계좌가 고른 종목과 피한 이유를 화면에 보여 주는 데 쓴다.

Revision ID: 0020
Revises: 0019
Create Date: 2026-12-24
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0020"
down_revision = "0019"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("paper_accounts", sa.Column("strategy_state", JSONB(), nullable=True))


def downgrade() -> None:
    op.drop_column("paper_accounts", "strategy_state")
