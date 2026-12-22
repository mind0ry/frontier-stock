"""다종목·전략 계좌 스키마: backtest_runs.kind에 portfolio 추가, paper_accounts에 전략·종목·신호 출처 컬럼.

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-22
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_constraint("ck_backtest_runs_kind", "backtest_runs", type_="check")
    op.create_check_constraint(
        "ck_backtest_runs_kind", "backtest_runs", "kind IN ('single','walk_forward','portfolio')"
    )
    op.add_column("paper_accounts", sa.Column("strategy", sa.String(50)))
    op.add_column(
        "paper_accounts",
        sa.Column("strategy_params", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
    )
    op.add_column(
        "paper_accounts",
        sa.Column("instrument_ids", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
    )
    op.add_column("paper_accounts", sa.Column("data_source", sa.String(50)))


def downgrade() -> None:
    op.drop_column("paper_accounts", "data_source")
    op.drop_column("paper_accounts", "instrument_ids")
    op.drop_column("paper_accounts", "strategy_params")
    op.drop_column("paper_accounts", "strategy")
    op.drop_constraint("ck_backtest_runs_kind", "backtest_runs", type_="check")
    op.create_check_constraint("ck_backtest_runs_kind", "backtest_runs", "kind IN ('single','walk_forward')")
