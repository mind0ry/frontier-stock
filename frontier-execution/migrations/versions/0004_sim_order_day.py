"""시뮬레이션 주문의 접수 시각을 저장한다. 미체결 수량을 당일 장이 바뀌면 만료시키는 기준이다.

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-23
"""

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("sim_orders", sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()))


def downgrade() -> None:
    op.drop_column("sim_orders", "created_at")
