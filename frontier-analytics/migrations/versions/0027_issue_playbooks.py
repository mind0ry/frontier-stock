"""이슈별 대응표(issue_playbooks)를 추가한다. 이슈 종목 매매가 가장 최근 표를 읽는다.

Revision ID: 0027
Revises: 0026
Create Date: 2026-12-24
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0027"
down_revision = "0026"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "issue_playbooks",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("data_source", sa.String(50), nullable=False),
        sa.Column("synthetic", sa.Boolean(), nullable=False),
        sa.Column("summary", JSONB(), nullable=False),
        sa.Column("entries", JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("issue_playbooks")
