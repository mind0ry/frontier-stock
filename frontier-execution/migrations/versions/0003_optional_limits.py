"""위험 정책에 선택 한도(거래량 대비 매수 비율, 계좌 총손실)를 추가한다. 비어 있으면 적용하지 않는다.

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-23
"""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("risk_policies", sa.Column("max_volume_ratio", sa.Numeric(7, 6)))
    op.add_column("risk_policies", sa.Column("max_total_loss", sa.Numeric(20, 6)))


def downgrade() -> None:
    op.drop_column("risk_policies", "max_total_loss")
    op.drop_column("risk_policies", "max_volume_ratio")
