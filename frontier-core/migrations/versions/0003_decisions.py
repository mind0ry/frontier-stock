"""투자 판단 스키마: decisions(판단·근거·시장 자료 스냅샷·리스크 검토·모의 주문 결과).

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-22
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "decisions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("employee_id", sa.String(50), sa.ForeignKey("employees.id"), nullable=False),
        sa.Column("instrument_id", sa.String(40), nullable=False),
        sa.Column("action", sa.String(10), nullable=False),
        sa.Column("quantity", sa.Integer()),
        sa.Column("rationale", sa.Text(), nullable=False),
        sa.Column("evidence", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("confidence", sa.Numeric(4, 3)),
        sa.Column("mode", sa.String(20), nullable=False),
        sa.Column("paper_account_id", sa.String(36)),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("task_id", sa.Uuid(), sa.ForeignKey("tasks.id")),
        sa.Column("context_snapshot", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("reviewer_id", sa.String(50), sa.ForeignKey("employees.id")),
        sa.Column("review_note", sa.Text()),
        sa.Column("reviewed_at", sa.DateTime(timezone=True)),
        sa.Column("execution", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("executed_at", sa.DateTime(timezone=True)),
        sa.Column("idempotency_key", sa.String(200), unique=True),
        sa.Column("request_hash", sa.String(64), nullable=False),
        sa.Column("trace_id", sa.String(64)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("action IN ('BUY','ADD','HOLD','SELL','WAIT')", name="ck_decisions_action"),
        sa.CheckConstraint("mode = 'paper'", name="ck_decisions_mode_paper_only"),
        sa.CheckConstraint(
            "status IN ('proposed','approved','rejected','executed','execution_failed','recorded')",
            name="ck_decisions_status",
        ),
    )
    op.create_index("ix_decisions_employee_id", "decisions", ["employee_id"])
    op.create_index("ix_decisions_instrument_id", "decisions", ["instrument_id"])
    op.create_index("ix_decisions_status", "decisions", ["status"])


def downgrade() -> None:
    op.drop_table("decisions")
