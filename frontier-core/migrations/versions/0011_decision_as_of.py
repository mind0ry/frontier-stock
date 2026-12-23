"""과거 재생 업무에서 나온 투자 판단의 가상 시각을 저장한다. 값이 없으면 실시간 판단이다.

Revision ID: 0011
Revises: 0010
Create Date: 2026-12-23
"""

import sqlalchemy as sa
from alembic import op

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("decisions", sa.Column("as_of", sa.DateTime(timezone=True)))


def downgrade() -> None:
    # 재생 판단이 남아 있으면 실시간 판단과 섞이므로 되돌리지 않는다 (기록을 지우지 않는다)
    if op.get_bind().scalar(sa.text("SELECT count(*) FROM decisions WHERE as_of IS NOT NULL")):
        raise RuntimeError("replay decisions exist; downgrade would mix them with normal decisions")
    op.drop_column("decisions", "as_of")
