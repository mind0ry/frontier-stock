"""업무 큐·이벤트 스키마: tasks(업무), schedules(정기 업무, 예시 1건 비활성 시드), inbound_events(이벤트 수신함).

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-22
"""

import json

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "tasks",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("employee_id", sa.String(50), sa.ForeignKey("employees.id"), nullable=False),
        sa.Column("kind", sa.String(30), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("instruction", sa.Text(), nullable=False),
        sa.Column("priority", sa.Integer(), nullable=False, server_default="5"),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("origin", sa.String(20), nullable=False),
        sa.Column("origin_ref", sa.String(200)),
        sa.Column("parent_id", sa.Uuid(), sa.ForeignKey("tasks.id")),
        sa.Column("depth", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("dedupe_key", sa.String(200), unique=True),
        sa.Column("idempotency_key", sa.String(200), unique=True),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("max_attempts", sa.Integer(), nullable=False, server_default="3"),
        sa.Column("run_after", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("timeout_seconds", sa.Integer(), nullable=False, server_default="120"),
        sa.Column("lease_owner", sa.String(100)),
        sa.Column("lease_expires_at", sa.DateTime(timezone=True)),
        sa.Column("cancel_requested", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("token_limit", sa.Integer(), nullable=False, server_default="20000"),
        sa.Column("tokens_used", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("result", sa.Text()),
        sa.Column("result_meta", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("error", sa.Text()),
        sa.Column("trace_id", sa.String(64)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("started_at", sa.DateTime(timezone=True)),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint(
            "status IN ('queued','running','succeeded','failed','cancelled')", name="ck_tasks_status"
        ),
        sa.CheckConstraint("origin IN ('ceo','schedule','event','employee')", name="ck_tasks_origin"),
        sa.CheckConstraint("priority BETWEEN 0 AND 9", name="ck_tasks_priority"),
    )
    op.create_index("ix_tasks_employee_id", "tasks", ["employee_id"])
    op.create_index("ix_tasks_status", "tasks", ["status"])
    # worker가 다음 업무를 고를 때 쓰는 부분 인덱스
    op.execute(
        "CREATE INDEX ix_tasks_claimable ON tasks (priority DESC, created_at) WHERE status IN ('queued','running')"
    )

    op.create_table(
        "schedules",
        sa.Column("id", sa.String(50), primary_key=True),
        sa.Column("employee_id", sa.String(50), sa.ForeignKey("employees.id"), nullable=False),
        sa.Column("kind", sa.String(30), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("instruction", sa.Text(), nullable=False),
        sa.Column("weekdays", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("local_time", sa.String(5), nullable=False),
        sa.Column("timezone", sa.String(50), nullable=False, server_default="Asia/Seoul"),
        sa.Column("priority", sa.Integer(), nullable=False, server_default="5"),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("last_run_at", sa.DateTime(timezone=True)),
        sa.Column("next_run_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    # 예시 정기 업무: 평일 국내 장 마감 후 시장 분석가 일일 복기 (기본 비활성 — PATCH로 활성화)
    op.execute(
        sa.text(
            "INSERT INTO schedules (id, employee_id, kind, title, instruction, weekdays, local_time, timezone, "
            "priority, enabled) VALUES (:id, :emp, :kind, :title, :inst, CAST(:days AS jsonb), :time, :tz, 5, false)"
        ).bindparams(
            id="daily-market-review",
            emp="market-analyst",
            kind="review",
            title="국내 시장 일일 복기",
            inst="오늘 국내 시장의 주요 움직임, 업종 흐름, 주요 공시·뉴스를 정리하고 내일 확인할 사항을 제안하라. "
            "근거가 부족한 내용은 추정으로 표시하라.",
            days=json.dumps([0, 1, 2, 3, 4]),
            time="16:30",
            tz="Asia/Seoul",
        )
    )

    op.create_table(
        "inbound_events",
        sa.Column("event_id", sa.Uuid(), primary_key=True),
        sa.Column("source_service", sa.String(50), nullable=False),
        sa.Column("type", sa.String(50), nullable=False),
        sa.Column("schema_version", sa.String(10), nullable=False),
        sa.Column("instrument_id", sa.String(40)),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("available_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("synthetic", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("payload", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("trace_id", sa.String(64)),
        sa.Column("disposition", sa.String(30), nullable=False),
        sa.Column("task_id", sa.Uuid(), sa.ForeignKey("tasks.id")),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_inbound_events_type", "inbound_events", ["type"])
    op.create_index("ix_inbound_events_instrument_id", "inbound_events", ["instrument_id"])


def downgrade() -> None:
    op.drop_table("inbound_events")
    op.drop_table("schedules")
    op.drop_table("tasks")
