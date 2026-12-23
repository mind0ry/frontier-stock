"""과거 재생 전용 모의 계좌를 위한 가상 시계를 추가한다. 값이 있으면 재생 계좌, 없으면 일반 모의 계좌다.

Revision ID: 0018
Revises: 0017
Create Date: 2026-12-23
"""

import sqlalchemy as sa
from alembic import op

revision = "0018"
down_revision = "0017"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("paper_accounts", sa.Column("replay_clock", sa.DateTime(timezone=True)))


def downgrade() -> None:
    # 재생 계좌가 남아 있으면 일반 계좌로 바뀌어 섞이므로 되돌리지 않는다 (기록을 지우지 않는다)
    if op.get_bind().scalar(sa.text("SELECT count(*) FROM paper_accounts WHERE replay_clock IS NOT NULL")):
        raise RuntimeError("replay accounts exist; downgrade would mix them with normal paper accounts")
    op.drop_column("paper_accounts", "replay_clock")
