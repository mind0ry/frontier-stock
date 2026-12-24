"""정기 일정에 하루 안의 반복(몇 분마다, 몇 시까지)을 추가한다. 장중 공시를 자주 수집하는 데 쓴다.

Revision ID: 0021
Revises: 0020
Create Date: 2026-12-24
"""

import sqlalchemy as sa
from alembic import op

revision = "0021"
down_revision = "0020"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("job_schedules", sa.Column("repeat_minutes", sa.Integer(), nullable=True))
    op.add_column("job_schedules", sa.Column("until_time", sa.String(5), nullable=True))


def downgrade() -> None:
    op.drop_column("job_schedules", "until_time")
    op.drop_column("job_schedules", "repeat_minutes")
