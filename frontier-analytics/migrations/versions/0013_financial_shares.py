"""정기보고서에 유통 주식 수와 수집 시각, 회사 전체 주식 일치 여부를 추가한다.

Revision ID: 0013
Revises: 0012
Create Date: 2026-12-22
"""

import sqlalchemy as sa
from alembic import op

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("financial_reports", sa.Column("shares_outstanding", sa.BigInteger()))
    op.add_column("financial_reports", sa.Column("shares_cover_company", sa.Boolean()))
    op.add_column("financial_reports", sa.Column("shares_observed_at", sa.DateTime(timezone=True)))


def downgrade() -> None:
    op.drop_column("financial_reports", "shares_observed_at")
    op.drop_column("financial_reports", "shares_cover_company")
    op.drop_column("financial_reports", "shares_outstanding")
