"""백테스트 종류 컬럼: backtest_runs.kind (single | walk_forward).

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-22
"""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("backtest_runs", sa.Column("kind", sa.String(20), nullable=False, server_default="single"))
    op.create_check_constraint("ck_backtest_runs_kind", "backtest_runs", "kind IN ('single','walk_forward')")


def downgrade() -> None:
    op.drop_constraint("ck_backtest_runs_kind", "backtest_runs", type_="check")
    op.drop_column("backtest_runs", "kind")
