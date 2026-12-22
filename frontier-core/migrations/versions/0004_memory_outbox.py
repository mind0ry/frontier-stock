"""학습 루프 스키마: memory_outbox(업무 결과 → memory 기억 후보 전달 대기열).

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-22
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "memory_outbox",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("task_id", sa.Uuid(), sa.ForeignKey("tasks.id")),
        sa.Column("payload", postgresql.JSONB(), nullable=False),
        sa.Column("idempotency_key", sa.String(200), nullable=False, unique=True),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("next_attempt_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("last_error", sa.Text()),
        sa.Column("memory_id", sa.String(36)),
        sa.Column("sent_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("status IN ('pending','sent','failed')", name="ck_memory_outbox_status"),
    )
    op.create_index("ix_memory_outbox_task_id", "memory_outbox", ["task_id"])
    op.create_index("ix_memory_outbox_status", "memory_outbox", ["status"])
    op.execute("CREATE INDEX ix_memory_outbox_pending ON memory_outbox (next_attempt_at) WHERE status = 'pending'")


def downgrade() -> None:
    op.drop_table("memory_outbox")
