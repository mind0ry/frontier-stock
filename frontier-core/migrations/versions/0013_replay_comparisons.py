"""AI를 포함한 재생 비교 실행(replay_comparisons)과 판단 계좌 연결의 재생 실행 범위.

Revision ID: 0013
Revises: 0012
Create Date: 2026-12-23
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "replay_comparisons",
        sa.Column("id", sa.Uuid, primary_key=True),
        sa.Column("request", JSONB, nullable=False),
        sa.Column("status", sa.String(20), nullable=False, index=True),
        sa.Column("accounts", JSONB, nullable=False),
        sa.Column("events", JSONB, nullable=False),
        sa.Column("next_event", sa.Integer, nullable=False),
        sa.Column("start_at", sa.DateTime(timezone=True)),
        sa.Column("end_at", sa.DateTime(timezone=True)),
        sa.Column("warnings", JSONB, nullable=False),
        sa.Column("result", JSONB),
        sa.Column("error", sa.Text),
        sa.Column("idempotency_key", sa.String(200), unique=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint("status IN ('preparing','running','finishing','succeeded','failed','cancelled')",
                           name="ck_replay_comparisons_status"),
    )
    op.add_column("decision_routes", sa.Column("replay_run_id", sa.Uuid, sa.ForeignKey("replay_comparisons.id")))
    op.add_column("decision_routes", sa.Column("signal_account_id", sa.String(36)))
    # 재생 실행에 묶인 연결은 재생 계좌에서만 쓴다
    op.create_check_constraint("ck_decision_routes_run_replay_only", "decision_routes", "replay_run_id IS NULL OR run_mode = 'replay'")


def downgrade() -> None:
    op.drop_constraint("ck_decision_routes_run_replay_only", "decision_routes", type_="check")
    op.drop_column("decision_routes", "signal_account_id")
    op.drop_column("decision_routes", "replay_run_id")
    op.drop_table("replay_comparisons")
