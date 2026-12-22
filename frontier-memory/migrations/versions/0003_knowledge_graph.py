"""지식 그래프 스키마: kg_nodes(개체, namespace·유형·이름 고유), kg_edges(관계, 출처별 고유, 확인/추론·유효기간·근거).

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
        "kg_nodes",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("namespace", sa.String(200), nullable=False),
        sa.Column("node_type", sa.String(30), nullable=False),
        sa.Column("name", sa.String(300), nullable=False),
        sa.Column("aliases", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("attributes", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("source", sa.String(200), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("namespace", "node_type", "name", name="uq_kg_nodes_identity"),
    )
    op.create_index("ix_kg_nodes_namespace", "kg_nodes", ["namespace"])
    op.execute("CREATE INDEX ix_kg_nodes_name_trgm ON kg_nodes USING gin (name gin_trgm_ops)")

    op.create_table(
        "kg_edges",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("namespace", sa.String(200), nullable=False),
        sa.Column("src_id", sa.Uuid(), sa.ForeignKey("kg_nodes.id"), nullable=False),
        sa.Column("dst_id", sa.Uuid(), sa.ForeignKey("kg_nodes.id"), nullable=False),
        sa.Column("relation", sa.String(30), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("confidence", sa.Numeric(4, 3)),
        sa.Column("source", sa.String(200), nullable=False),
        sa.Column("source_ref", sa.Text()),
        sa.Column("valid_from", sa.DateTime(timezone=True)),
        sa.Column("valid_until", sa.DateTime(timezone=True)),
        sa.Column("evidence", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("src_id", "dst_id", "relation", "source", name="uq_kg_edges_identity"),
        sa.CheckConstraint("status IN ('confirmed','inferred')", name="ck_kg_edges_status"),
        sa.CheckConstraint("src_id <> dst_id", name="ck_kg_edges_no_self_loop"),
    )
    op.create_index("ix_kg_edges_namespace", "kg_edges", ["namespace"])
    op.create_index("ix_kg_edges_src_id", "kg_edges", ["src_id"])
    op.create_index("ix_kg_edges_dst_id", "kg_edges", ["dst_id"])


def downgrade() -> None:
    op.drop_table("kg_edges")
    op.drop_table("kg_nodes")
