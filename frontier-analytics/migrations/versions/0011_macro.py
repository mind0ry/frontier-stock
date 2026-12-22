"""경제지표 관측값(macro_observations). 개정된 값은 새 행으로 쌓인다.

Revision ID: 0011
Revises: 0010
Create Date: 2026-12-22
"""

import sqlalchemy as sa
from alembic import op

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "macro_observations",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("series_id", sa.String(50), nullable=False),
        sa.Column("source", sa.String(50), nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("value", sa.Numeric(20, 6), nullable=False),
        sa.Column("available_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_macro_observations_lookup", "macro_observations", ["series_id", "source", "day", "available_at"])


def downgrade() -> None:
    op.drop_table("macro_observations")
