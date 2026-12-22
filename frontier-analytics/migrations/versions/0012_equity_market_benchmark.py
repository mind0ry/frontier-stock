"""모의 계좌 평가액 스냅샷에 비교용 시장 ETF 종가·거래일·출처를 추가한다.

Revision ID: 0012
Revises: 0011
Create Date: 2026-12-22
"""

import sqlalchemy as sa
from alembic import op

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("paper_equity_snapshots", sa.Column("market_trade_date", sa.Date()))
    op.add_column("paper_equity_snapshots", sa.Column("market_source", sa.String(50)))
    op.add_column("paper_equity_snapshots", sa.Column("market_close", sa.Numeric(20, 6)))


def downgrade() -> None:
    op.drop_column("paper_equity_snapshots", "market_close")
    op.drop_column("paper_equity_snapshots", "market_source")
    op.drop_column("paper_equity_snapshots", "market_trade_date")
