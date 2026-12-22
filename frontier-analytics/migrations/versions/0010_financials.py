"""재무 데이터: 정기보고서별 주요 계정(financial_reports).

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-22
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "financial_reports",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("instrument_id", sa.String(40), sa.ForeignKey("instruments.instrument_id"), nullable=False),
        sa.Column("source", sa.String(50), nullable=False),
        sa.Column("report_id", sa.String(50), nullable=False),
        sa.Column("period_end", sa.Date(), nullable=False),
        sa.Column("months", sa.Integer(), nullable=False),
        sa.Column("basis", sa.String(20), nullable=False),
        sa.Column("currency", sa.String(10), nullable=False),
        sa.Column("values", JSONB(), nullable=False),
        sa.Column("prior", JSONB(), nullable=False),
        sa.Column("available_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        # 종목 조회 색인을 겸한다
        sa.UniqueConstraint("instrument_id", "source", "report_id", "period_end", name="uq_financial_reports_report"),
        sa.CheckConstraint("basis IN ('consolidated','separate')", name="ck_financial_reports_basis"),
        sa.CheckConstraint("months IN (3,6,9,12)", name="ck_financial_reports_months"),
    )


def downgrade() -> None:
    op.drop_table("financial_reports")
