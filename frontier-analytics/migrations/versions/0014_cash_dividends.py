"""종목별 현금배당 공시와 모의 계좌별 지급 이력을 추가한다.

Revision ID: 0014
Revises: 0013
Create Date: 2026-12-22
"""

import sqlalchemy as sa
from alembic import op

revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "cash_dividends",
        sa.Column("instrument_id", sa.String(40), sa.ForeignKey("instruments.instrument_id"), primary_key=True),
        sa.Column("ex_date", sa.Date(), primary_key=True),
        sa.Column("synthetic", sa.Boolean(), primary_key=True),
        sa.Column("pay_date", sa.Date(), nullable=False),
        sa.Column("amount_per_share", sa.Numeric(20, 6), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("source", sa.String(50), nullable=False),
        sa.Column("source_ref", sa.String(500), nullable=False),
        sa.Column("available_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("pay_date >= ex_date", name="ck_cash_dividends_dates"),
        sa.CheckConstraint("amount_per_share > 0", name="ck_cash_dividends_amount"),
    )
    op.create_table(
        "paper_dividend_payments",
        sa.Column("account_id", sa.Uuid(), sa.ForeignKey("paper_accounts.id"), primary_key=True),
        sa.Column("instrument_id", sa.String(40), primary_key=True),
        sa.Column("ex_date", sa.Date(), primary_key=True),
        sa.Column("synthetic", sa.Boolean(), primary_key=True),
        sa.Column("shares", sa.BigInteger(), nullable=False),
        sa.Column("amount", sa.Numeric(20, 6), nullable=False),
        sa.Column("credited_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ("instrument_id", "ex_date", "synthetic"),
            ("cash_dividends.instrument_id", "cash_dividends.ex_date", "cash_dividends.synthetic"),
        ),
    )


def downgrade() -> None:
    op.drop_table("paper_dividend_payments")
    op.drop_table("cash_dividends")
