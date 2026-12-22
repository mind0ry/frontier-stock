"""가격 조정 스키마: price_adjustments(종목·출처별 조정 기준일과 비율), paper_corporate_actions(모의 계좌에 적용한 기록).

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-22
"""

import sqlalchemy as sa
from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "price_adjustments",
        sa.Column("instrument_id", sa.String(40), sa.ForeignKey("instruments.instrument_id"), primary_key=True),
        sa.Column("source", sa.String(50), primary_key=True),
        sa.Column("ex_date", sa.Date(), primary_key=True),
        sa.Column("ratio", sa.Numeric(20, 10), nullable=False),
        sa.Column("uncertainty", sa.Numeric(20, 10), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("ratio > 0", name="ck_price_adjustments_ratio"),
    )
    op.create_table(
        "paper_corporate_actions",
        sa.Column("account_id", sa.Uuid(), sa.ForeignKey("paper_accounts.id"), primary_key=True),
        sa.Column("instrument_id", sa.String(40), sa.ForeignKey("instruments.instrument_id"), primary_key=True),
        sa.Column("ex_date", sa.Date(), primary_key=True),
        sa.Column("ratio", sa.Numeric(20, 10), nullable=False),
        sa.Column("quantity_delta", sa.BigInteger(), nullable=False),
        sa.Column("cash_in_lieu", sa.Numeric(20, 6), nullable=False),
        sa.Column("applied_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )


def downgrade() -> None:
    op.drop_table("paper_corporate_actions")
    op.drop_table("price_adjustments")
