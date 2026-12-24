"""종목별 상장주식수(listed_shares)를 추가한다. 값이 바뀐 날만 저장한다. 시가총액, PBR·PER 조건 연구에 쓴다.

Revision ID: 0025
Revises: 0024
Create Date: 2026-12-24
"""

import sqlalchemy as sa
from alembic import op

revision = "0025"
down_revision = "0024"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "listed_shares",
        sa.Column("instrument_id", sa.String(40), sa.ForeignKey("instruments.instrument_id"), primary_key=True),
        sa.Column("source", sa.String(50), primary_key=True),
        sa.Column("trade_date", sa.Date(), primary_key=True),
        sa.Column("shares", sa.BigInteger(), nullable=False),
        sa.Column("available_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("listed_shares")
