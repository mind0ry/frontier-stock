"""정기 작업 일정에 거래소 달력을 추가한다. 비어 있으면 기존처럼 요일만 본다.

Revision ID: 0015
Revises: 0014
Create Date: 2026-12-23
"""

import sqlalchemy as sa
from alembic import op

revision = "0015"
down_revision = "0014"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("job_schedules", sa.Column("calendar", sa.String(10)))


def downgrade() -> None:
    op.drop_column("job_schedules", "calendar")
