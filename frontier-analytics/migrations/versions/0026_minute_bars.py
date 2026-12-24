"""1분봉(minute_bars)을 추가하고 모의 주문의 체결 방식에 intraday(단타 계좌의 1분봉 체결)를 허용한다.

Revision ID: 0026
Revises: 0025
Create Date: 2026-12-24
"""

import sqlalchemy as sa
from alembic import op

revision = "0026"
down_revision = "0025"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "minute_bars",
        sa.Column("instrument_id", sa.String(40), sa.ForeignKey("instruments.instrument_id"), primary_key=True),
        sa.Column("source", sa.String(50), primary_key=True),
        sa.Column("bar_time", sa.DateTime(timezone=True), primary_key=True),
        sa.Column("open", sa.Numeric(20, 6), nullable=False),
        sa.Column("high", sa.Numeric(20, 6), nullable=False),
        sa.Column("low", sa.Numeric(20, 6), nullable=False),
        sa.Column("close", sa.Numeric(20, 6), nullable=False),
        sa.Column("volume", sa.BigInteger(), nullable=False),
        sa.Column("available_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_minute_bars_bar_time", "minute_bars", ["bar_time"])
    op.drop_constraint("ck_paper_orders_fill_timing", "paper_orders", type_="check")
    op.create_check_constraint("ck_paper_orders_fill_timing", "paper_orders", "fill_timing IN ('last_close', 'next_open', 'intraday')")


def downgrade() -> None:
    # 단타 체결 기록이 남아 있으면 되돌릴 수 없다 (기록을 지우지 않는다)
    op.drop_constraint("ck_paper_orders_fill_timing", "paper_orders", type_="check")
    op.create_check_constraint("ck_paper_orders_fill_timing", "paper_orders", "fill_timing IN ('last_close', 'next_open')")
    op.drop_index("ix_minute_bars_bar_time", table_name="minute_bars")
    op.drop_table("minute_bars")
