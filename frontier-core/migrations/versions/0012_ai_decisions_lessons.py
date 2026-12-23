"""AI 답변을 판단으로 바꾸고 복기·교훈 재확인을 하기 위한 저장 구조.

업무 매개변수(tasks.params), 판단을 낸 모델과 학습 종료일 구분, 판단 계좌 연결(decision_routes), 교훈(lessons), 교훈 재확인(lesson_checks).

Revision ID: 0012
Revises: 0011
Create Date: 2026-12-23
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None


def _time(name: str, nullable: bool = False, default: bool = True) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=nullable, server_default=sa.func.now() if default else None)


def upgrade() -> None:
    op.add_column("tasks", sa.Column("params", JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")))
    op.add_column("decisions", sa.Column("model", sa.String(100)))
    op.add_column("decisions", sa.Column("knowledge", sa.String(20)))
    op.create_check_constraint("ck_decisions_knowledge", "decisions",
                               "knowledge IN ('after_cutoff','before_cutoff','unknown')")
    op.create_table(
        "decision_routes",
        sa.Column("paper_account_id", sa.String(36), primary_key=True),
        sa.Column("employee_id", sa.String(50), sa.ForeignKey("employees.id"), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("run_mode", sa.String(10), nullable=False),
        sa.Column("auto_execute", sa.Boolean, nullable=False),
        sa.Column("enabled", sa.Boolean, nullable=False),
        _time("active_since"),
        sa.CheckConstraint("run_mode IN ('normal','replay')", name="ck_decision_routes_run_mode"),
        # 실시간 판단은 항상 독립 검토를 거친다
        sa.CheckConstraint("NOT auto_execute OR run_mode = 'replay'", name="ck_decision_routes_auto_replay_only"),
    )
    op.create_table(
        "lessons",
        sa.Column("id", sa.Uuid, primary_key=True),
        sa.Column("decision_id", sa.Uuid, sa.ForeignKey("decisions.id"), nullable=False, index=True),
        sa.Column("task_id", sa.Uuid, sa.ForeignKey("tasks.id"), nullable=False),
        sa.Column("employee_id", sa.String(50), sa.ForeignKey("employees.id"), nullable=False),
        sa.Column("rule", sa.Text, nullable=False),
        sa.Column("applies_when", sa.Text, nullable=False),
        sa.Column("horizon_days", sa.Integer, nullable=False),
        sa.Column("run_mode", sa.String(10), nullable=False),
        sa.Column("provider", sa.String(50), nullable=False),
        sa.Column("synthetic", sa.Boolean, nullable=False),
        _time("learned_until", default=False),
        sa.Column("status", sa.String(20), nullable=False, index=True),
        sa.Column("examined", sa.Integer, nullable=False, server_default="0"),
        sa.Column("applied", sa.Integer, nullable=False, server_default="0"),
        sa.Column("hits", sa.Integer, nullable=False, server_default="0"),
        sa.Column("chance_probability", sa.Float),
        _time("concluded_at", nullable=True, default=False),
        _time("created_at"),
        sa.CheckConstraint("status IN ('testing','confirmed','refuted','inconclusive')", name="ck_lessons_status"),
    )
    op.create_table(
        "lesson_checks",
        sa.Column("lesson_id", sa.Uuid, sa.ForeignKey("lessons.id"), primary_key=True),
        sa.Column("decision_id", sa.Uuid, sa.ForeignKey("decisions.id"), primary_key=True),
        sa.Column("task_id", sa.Uuid, sa.ForeignKey("tasks.id"), nullable=False),
        # up | down | none(교훈이 해당하지 않음)
        sa.Column("direction", sa.String(4), nullable=False),
        sa.Column("outcome_return", sa.Numeric(12, 6), nullable=False),
        sa.Column("hit", sa.Boolean),
        _time("created_at"),
    )


def downgrade() -> None:
    op.drop_table("lesson_checks")
    op.drop_table("lessons")
    op.drop_table("decision_routes")
    op.drop_constraint("ck_decisions_knowledge", "decisions", type_="check")
    op.drop_column("decisions", "knowledge")
    op.drop_column("decisions", "model")
    op.drop_column("tasks", "params")
