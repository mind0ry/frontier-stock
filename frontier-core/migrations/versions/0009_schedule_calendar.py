"""정기 업무에 거래소 달력을 추가하고 국내 시장 일일 복기에 한국 달력을 지정한다.

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-23
"""

import sqlalchemy as sa
from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("schedules", sa.Column("calendar", sa.String(10)))
    op.execute("UPDATE schedules SET calendar = 'XKRX' WHERE id = 'daily-market-review' AND timezone = 'Asia/Seoul'")


def downgrade() -> None:
    op.drop_column("schedules", "calendar")
