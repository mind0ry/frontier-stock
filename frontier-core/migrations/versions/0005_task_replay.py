"""replay 업무 스키마: tasks.run_mode(normal | replay), tasks.as_of(가상 시각).

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-22
"""

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("tasks", sa.Column("run_mode", sa.String(10), nullable=False, server_default="normal"))
    op.add_column("tasks", sa.Column("as_of", sa.DateTime(timezone=True)))
    op.create_check_constraint("ck_tasks_run_mode", "tasks", "run_mode IN ('normal','replay')")


def downgrade() -> None:
    op.drop_constraint("ck_tasks_run_mode", "tasks", type_="check")
    op.drop_column("tasks", "as_of")
    op.drop_column("tasks", "run_mode")
