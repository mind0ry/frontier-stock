"""아직 임베딩하지 않은 문서 청크를 빨리 찾기 위한 부분 인덱스를 추가한다.

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-23
"""

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index("ix_document_chunks_unembedded", "document_chunks", ["document_id", "seq"],
                    postgresql_where=sa.text("embedding_model IS NULL"))


def downgrade() -> None:
    op.drop_index("ix_document_chunks_unembedded", table_name="document_chunks")
