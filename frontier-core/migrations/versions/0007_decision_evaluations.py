"""판단 평가 스키마: decision_evaluations (판단·기간마다 1건).

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-22
"""

import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "decision_evaluations",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("decision_id", sa.Uuid(), sa.ForeignKey("decisions.id"), nullable=False),
        sa.Column("horizon_days", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("base_close", sa.Numeric(20, 6)),
        sa.Column("base_date", sa.Date()),
        sa.Column("eval_close", sa.Numeric(20, 6)),
        sa.Column("eval_date", sa.Date()),
        sa.Column("price_return", sa.Numeric(12, 6)),
        sa.Column("hit", sa.Boolean()),
        sa.Column("data_source", sa.String(50)),
        sa.Column("synthetic", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("note", sa.Text()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("decision_id", "horizon_days", name="uq_decision_evaluations_horizon"),
        sa.CheckConstraint("status IN ('evaluated','no_data')", name="ck_decision_evaluations_status"),
    )


def downgrade() -> None:
    op.drop_table("decision_evaluations")
