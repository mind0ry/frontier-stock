"""모의 계좌의 입출금 기록(paper_cash_flows)과, 돈을 넣고 빼도 수익률이 흔들리지 않게 하는 순출금액·보정 배수를 추가한다.

Revision ID: 0024
Revises: 0023
Create Date: 2026-12-24
"""

import sqlalchemy as sa
from alembic import op

revision = "0024"
down_revision = "0023"
branch_labels = None
depends_on = None

TABLES = ("paper_accounts", "paper_equity_snapshots")


def upgrade() -> None:
    for table in TABLES:
        op.add_column(table, sa.Column("withdrawn", sa.Numeric(20, 6), nullable=False, server_default="0"))
        op.add_column(table, sa.Column("flow_factor", sa.Numeric(24, 12), nullable=False, server_default="1"))
    op.create_table(
        "paper_cash_flows",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("account_id", sa.Uuid(), sa.ForeignKey("paper_accounts.id"), nullable=False, index=True),
        # withdrawal(출금) | deposit(입금). amount는 항상 양수
        sa.Column("kind", sa.String(10), nullable=False),
        sa.Column("amount", sa.Numeric(20, 6), nullable=False),
        sa.Column("equity_before", sa.Numeric(20, 6), nullable=False),
        sa.Column("note", sa.String(200), nullable=True),
        sa.Column("idempotency_key", sa.String(200), nullable=True, unique=True),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("paper_cash_flows")
    for table in TABLES:
        op.drop_column(table, "flow_factor")
        op.drop_column(table, "withdrawn")
