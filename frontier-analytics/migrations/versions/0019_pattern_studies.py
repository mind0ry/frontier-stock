"""전 종목 조건별 모의 매매 연구 결과 테이블(pattern_studies)을 추가한다.

Revision ID: 0019
Revises: 0018
Create Date: 2026-12-23
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0019"
down_revision = "0018"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "pattern_studies",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("data_source", sa.String(50), nullable=False),
        sa.Column("synthetic", sa.Boolean(), nullable=False),
        sa.Column("params", JSONB(), nullable=False),
        sa.Column("summary", JSONB(), nullable=False),
        sa.Column("results", JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("pattern_studies")
