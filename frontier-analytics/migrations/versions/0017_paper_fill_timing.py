"""모의 주문에 체결 시점(마지막 종가 | 다음 장 시가), 주문 당시 기준 가격, 대기 상태를 추가하고 계좌에 비교 그룹을 추가한다.

Revision ID: 0017
Revises: 0016
Create Date: 2026-12-23
"""

import sqlalchemy as sa
from alembic import op

revision = "0017"
down_revision = "0016"
branch_labels = None
depends_on = None

_ORDERS = "paper_orders"


def upgrade() -> None:
    op.add_column(_ORDERS, sa.Column("fill_timing", sa.String(20), nullable=False, server_default="last_close"))
    op.add_column(_ORDERS, sa.Column("reference_price", sa.Numeric(20, 6)))
    op.add_column(_ORDERS, sa.Column("reference_date", sa.Date()))
    op.alter_column(_ORDERS, "fill_timing", server_default=None)
    op.create_check_constraint("ck_paper_orders_fill_timing", _ORDERS, "fill_timing IN ('last_close','next_open')")
    op.drop_constraint("ck_paper_orders_status", _ORDERS, type_="check")
    op.create_check_constraint("ck_paper_orders_status", _ORDERS,
                               "status IN ('pending','filled','partially_filled','rejected')")
    op.create_index("ix_paper_orders_pending", _ORDERS, ["account_id"], postgresql_where=sa.text("status = 'pending'"))
    op.add_column("paper_accounts", sa.Column("comparison_group", sa.String(20)))


def downgrade() -> None:
    op.drop_column("paper_accounts", "comparison_group")
    op.drop_index("ix_paper_orders_pending", table_name=_ORDERS)
    # 이전 구조에는 대기 상태가 없으므로 아직 체결되지 않은 주문은 거절로 끝낸다
    op.execute("UPDATE paper_orders SET status = 'rejected', reject_reason = 'cancelled by downgrade' WHERE status = 'pending'")
    op.drop_constraint("ck_paper_orders_status", _ORDERS, type_="check")
    op.create_check_constraint("ck_paper_orders_status", _ORDERS, "status IN ('filled','partially_filled','rejected')")
    op.drop_constraint("ck_paper_orders_fill_timing", _ORDERS, type_="check")
    for column in ("reference_date", "reference_price", "fill_timing"):
        op.drop_column(_ORDERS, column)
