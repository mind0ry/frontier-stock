"""모의 계좌에 출금 예정 금액(reserved_cash)과 메모를 추가한다. 이 금액은 매수에 쓰지 않고, 현금이 모자라면 보유 종목을 팔아 마련한다.

Revision ID: 0022
Revises: 0021
Create Date: 2026-12-24
"""

import sqlalchemy as sa
from alembic import op

revision = "0022"
down_revision = "0021"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("paper_accounts", sa.Column("reserved_cash", sa.Numeric(20, 6), nullable=False, server_default="0"))
    op.add_column("paper_accounts", sa.Column("reserve_note", sa.String(200), nullable=True))


def downgrade() -> None:
    op.drop_column("paper_accounts", "reserve_note")
    op.drop_column("paper_accounts", "reserved_cash")
