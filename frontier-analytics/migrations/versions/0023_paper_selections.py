"""전 종목 규칙 계좌의 선정 이력(paper_selections)을 추가한다. 달마다 고른 종목과 피한 종목을 남겨 나중에 성적을 비교한다.

Revision ID: 0023
Revises: 0022
Create Date: 2026-12-24
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0023"
down_revision = "0022"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "paper_selections",
        sa.Column("account_id", sa.Uuid(), sa.ForeignKey("paper_accounts.id"), primary_key=True),
        sa.Column("trade_date", sa.Date(), primary_key=True),
        sa.Column("state", JSONB(), nullable=False),
        sa.Column("selected_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("paper_selections")
