"""문서 스키마: documents(원본 문서, namespace별 내용 해시 고유), document_chunks(청크·bigram tsvector·임베딩, FTS·trigram·HNSW 인덱스).

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-22
"""

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects import postgresql

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "documents",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("namespace", sa.String(200), nullable=False),
        sa.Column("title", sa.String(500), nullable=False),
        sa.Column("source", sa.String(200), nullable=False),
        sa.Column("source_ref", sa.Text()),
        sa.Column("mode", sa.String(20), nullable=False),
        sa.Column("mime_type", sa.String(50), nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True)),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("content_hash", sa.String(64), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("chunk_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("metadata", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("namespace", "content_hash", name="uq_documents_namespace_hash"),
        sa.CheckConstraint(
            "mode IN ('replay','paper','broker_mock','shadow','live','general','dev')", name="ck_documents_mode"
        ),
    )
    op.create_index("ix_documents_namespace", "documents", ["namespace"])
    op.create_index("ix_documents_observed_at", "documents", ["observed_at"])

    op.create_table(
        "document_chunks",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("document_id", sa.Uuid(), sa.ForeignKey("documents.id", ondelete="CASCADE"), nullable=False),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("char_start", sa.Integer(), nullable=False),
        sa.Column("char_end", sa.Integer(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("search_text", sa.Text(), nullable=False),
        sa.Column(
            "search_tsv", postgresql.TSVECTOR(), sa.Computed("to_tsvector('simple', search_text)", persisted=True)
        ),
        sa.Column("embedding", Vector(384)),
        sa.Column("embedding_model", sa.String(100)),
        sa.UniqueConstraint("document_id", "seq", name="uq_document_chunks_seq"),
    )
    op.create_index("ix_document_chunks_document_id", "document_chunks", ["document_id"])
    op.execute("CREATE INDEX ix_document_chunks_search_tsv ON document_chunks USING gin (search_tsv)")
    op.execute("CREATE INDEX ix_document_chunks_content_trgm ON document_chunks USING gin (content gin_trgm_ops)")
    op.execute(
        "CREATE INDEX ix_document_chunks_embedding_hnsw ON document_chunks USING hnsw (embedding vector_cosine_ops)"
    )


def downgrade() -> None:
    op.drop_table("document_chunks")
    op.drop_table("documents")
