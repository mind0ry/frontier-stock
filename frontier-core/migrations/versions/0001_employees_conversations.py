"""초기 스키마: employees(직원), conversations(대화), messages(메시지) 테이블과 직원 5명 시드.

시드 값은 employees/catalog.py의 복사본이다. 마이그레이션은 앱 코드 변경과 무관하게 재현되어야 하므로 import하지 않는다.

Revision ID: 0001
Revises:
Create Date: 2026-12-22
"""

import json

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

_COMMON = ["analysis:read", "memory:search", "memory:propose"]
SEED = [
    ("cio", "cio", "CIO (투자총괄)", "분석 종합, 자금 배분 제안, 투자 판단, 업무 조정",
     _COMMON + ["decision:propose", "task:assign", "meeting:convene"]),
    ("market-analyst", "market_analyst", "시장 분석가", "거시경제, 뉴스, 산업, 시장 상태 분석",
     _COMMON + ["report:write"]),
    ("company-analyst", "company_analyst", "기업 분석가", "재무, 실적, 가치평가, 공급망 분석",
     _COMMON + ["report:write"]),
    ("risk-manager", "risk_manager", "리스크 관리자", "독립 반론, 위험 검토, 투자 근거 검증",
     _COMMON + ["risk:review", "memory:verify"]),
    ("strategy-researcher", "strategy_researcher", "전략 연구원", "신규 가설, 백테스트, 실험, 성과 개선",
     _COMMON + ["research:backtest", "strategy:propose"]),
]


def upgrade() -> None:
    op.create_table(
        "employees",
        sa.Column("id", sa.String(50), primary_key=True),
        sa.Column("role", sa.String(50), nullable=False, unique=True),
        sa.Column("display_name", sa.String(100), nullable=False),
        sa.Column("responsibilities", sa.Text(), nullable=False),
        sa.Column("permissions", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    # JSONB 값을 문자열로 넘겨 CAST한다 (오프라인 SQL 생성 --sql 에서도 렌더링 가능하도록).
    insert = sa.text(
        "INSERT INTO employees (id, role, display_name, responsibilities, permissions) "
        "VALUES (:id, :role, :name, :resp, CAST(:perms AS jsonb))"
    )
    for i, r, n, d, perms in SEED:
        op.execute(insert.bindparams(id=i, role=r, name=n, resp=d, perms=json.dumps(perms, ensure_ascii=False)))

    op.create_table(
        "conversations",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("employee_id", sa.String(50), sa.ForeignKey("employees.id"), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("channel", sa.String(20), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="open"),
        sa.Column("last_seq", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("channel IN ('api','telegram','web')", name="ck_conversations_channel"),
        sa.CheckConstraint("status IN ('open','closed')", name="ck_conversations_status"),
    )
    op.create_index("ix_conversations_employee_id", "conversations", ["employee_id"])

    op.create_table(
        "messages",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("conversation_id", sa.Uuid(), sa.ForeignKey("conversations.id"), nullable=False),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("role", sa.String(20), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("reply_to_id", sa.Uuid(), sa.ForeignKey("messages.id"), unique=True),
        sa.Column("idempotency_key", sa.String(200), unique=True),
        sa.Column("request_hash", sa.String(64)),
        sa.Column("provider", sa.String(50)),
        sa.Column("model", sa.String(100)),
        sa.Column("prompt_version", sa.String(50)),
        sa.Column("usage", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("trace_id", sa.String(64)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("conversation_id", "seq", name="uq_messages_conversation_seq"),
        sa.CheckConstraint("role IN ('ceo','employee','system')", name="ck_messages_role"),
    )
    op.create_index("ix_messages_conversation_id", "messages", ["conversation_id"])


def downgrade() -> None:
    op.drop_table("messages")
    op.drop_table("conversations")
    op.drop_table("employees")
