"""모의 주문에 실제 체결 수량을 추가하고 부분 체결 상태를 허용한다. 기존 체결 주문은 전량 체결이었으므로 주문 수량으로 채운다.

Revision ID: 0016
Revises: 0015
Create Date: 2026-12-23
"""

import sqlalchemy as sa
from alembic import op

revision = "0016"
down_revision = "0015"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("paper_orders", sa.Column("filled_quantity", sa.BigInteger(), nullable=False, server_default="0"))
    op.execute("UPDATE paper_orders SET filled_quantity = quantity WHERE status = 'filled'")
    op.alter_column("paper_orders", "filled_quantity", server_default=None)
    op.drop_constraint("ck_paper_orders_status", "paper_orders", type_="check")
    op.create_check_constraint("ck_paper_orders_status", "paper_orders", "status IN ('filled','partially_filled','rejected')")


def downgrade() -> None:
    # 이전 구조에는 부분 체결이 없으므로 체결된 수량만큼의 전량 체결 주문으로 바꾼다
    op.execute("UPDATE paper_orders SET quantity = filled_quantity, status = 'filled' WHERE status = 'partially_filled'")
    op.drop_constraint("ck_paper_orders_status", "paper_orders", type_="check")
    op.create_check_constraint("ck_paper_orders_status", "paper_orders", "status IN ('filled','rejected')")
    op.drop_column("paper_orders", "filled_quantity")
