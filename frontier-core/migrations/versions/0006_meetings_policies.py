"""회의·정책 스키마: meetings, meeting_messages, policies(키별 활성 버전 1개 부분 고유 인덱스).

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-22
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "meetings",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("topic", sa.Text(), nullable=False),
        sa.Column("participants", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("max_rounds", sa.Integer(), nullable=False),
        sa.Column("token_limit", sa.Integer(), nullable=False),
        sa.Column("tokens_used", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("summary", sa.Text()),
        sa.Column("error", sa.Text()),
        sa.Column("trace_id", sa.String(64)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint("status IN ('completed','stopped_budget','failed')", name="ck_meetings_status"),
        sa.CheckConstraint("max_rounds BETWEEN 1 AND 3", name="ck_meetings_rounds"),
    )
    op.create_table(
        "meeting_messages",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("meeting_id", sa.Uuid(), sa.ForeignKey("meetings.id"), nullable=False),
        sa.Column("round", sa.Integer(), nullable=False),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("employee_id", sa.String(50), sa.ForeignKey("employees.id"), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("provider", sa.String(50), nullable=False),
        sa.Column("model", sa.String(100), nullable=False),
        sa.Column("usage", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("meeting_id", "seq", name="uq_meeting_messages_seq"),
    )
    op.create_index("ix_meeting_messages_meeting_id", "meeting_messages", ["meeting_id"])

    op.create_table(
        "policies",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("key", sa.String(100), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("value", postgresql.JSONB(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("created_by", sa.String(50), nullable=False),
        sa.Column("approved_by", sa.String(50)),
        sa.Column("approval_note", sa.Text()),
        sa.Column("approved_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("key", "version", name="uq_policies_key_version"),
        sa.CheckConstraint("status IN ('draft','active','retired')", name="ck_policies_status"),
    )
    op.create_index("ix_policies_key", "policies", ["key"])
    op.execute("CREATE UNIQUE INDEX uq_policies_one_active ON policies (key) WHERE status = 'active'")


def downgrade() -> None:
    op.drop_table("policies")
    op.drop_table("meeting_messages")
    op.drop_table("meetings")
