"""replay 스키마: replay_runs(과거 구간 재생 실행), outbox_messages.replay_run_id·payload(재생 본문).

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
        "replay_runs",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("instrument_ids", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("start", sa.Date(), nullable=False),
        sa.Column("end", sa.Date(), nullable=False),
        sa.Column("data_source", sa.String(50), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("events_total", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("timeline", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint("status IN ('planned','published')", name="ck_replay_runs_status"),
    )
    op.add_column("outbox_messages", sa.Column("replay_run_id", sa.Uuid()))
    op.add_column("outbox_messages", sa.Column("payload", postgresql.JSONB()))
    op.create_index("ix_outbox_messages_replay_run_id", "outbox_messages", ["replay_run_id"])


def downgrade() -> None:
    op.drop_index("ix_outbox_messages_replay_run_id", "outbox_messages")
    op.drop_column("outbox_messages", "payload")
    op.drop_column("outbox_messages", "replay_run_id")
    op.drop_table("replay_runs")
