"""회의를 업무 큐에서 실행하기 위한 상태(queued·running)와 업무 연결, 회의에 쓴 참고 자료 보관.

Revision ID: 0014
Revises: 0013
Create Date: 2026-12-24
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("meetings", sa.Column("task_id", sa.Uuid, sa.ForeignKey("tasks.id"), unique=True))
    op.add_column("meetings", sa.Column("context", JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")))
    op.drop_constraint("ck_meetings_status", "meetings", type_="check")
    op.create_check_constraint("ck_meetings_status", "meetings",
                               "status IN ('queued','running','completed','stopped_budget','failed')")


def downgrade() -> None:
    # 끝나지 않은 회의는 예전 상태 값으로 나타낼 수 없어 실패로 바꾼다
    op.execute("UPDATE meetings SET status = 'failed', error = 'downgraded' WHERE status IN ('queued','running')")
    op.drop_constraint("ck_meetings_status", "meetings", type_="check")
    op.create_check_constraint("ck_meetings_status", "meetings", "status IN ('completed','stopped_budget','failed')")
    op.drop_column("meetings", "context")
    op.drop_column("meetings", "task_id")
