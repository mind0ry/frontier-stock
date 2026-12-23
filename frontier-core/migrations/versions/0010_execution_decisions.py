"""판단을 execution 서비스 계좌로도 실행할 수 있게 한다: 계좌 열, 실행 모드(execution), 진행 중·shadow 상태 추가.

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-23
"""

import sqlalchemy as sa
from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None

OLD = "status IN ('proposed','approved','rejected','executed','execution_failed','recorded')"
NEW = "status IN ('proposed','approved','rejected','submitted','executed','shadowed','execution_failed','recorded')"


def upgrade() -> None:
    op.add_column("decisions", sa.Column("execution_account_id", sa.String(36)))
    op.drop_constraint("ck_decisions_mode_paper_only", "decisions", type_="check")
    op.create_check_constraint("ck_decisions_mode", "decisions", "mode IN ('paper','execution')")
    op.drop_constraint("ck_decisions_status", "decisions", type_="check")
    op.create_check_constraint("ck_decisions_status", "decisions", NEW)


def downgrade() -> None:
    # execution 판단이 남아 있으면 제약을 되돌릴 수 없어 여기서 실패한다 (기록을 지우지 않는다)
    op.drop_constraint("ck_decisions_status", "decisions", type_="check")
    op.create_check_constraint("ck_decisions_status", "decisions", OLD)
    op.drop_constraint("ck_decisions_mode", "decisions", type_="check")
    op.create_check_constraint("ck_decisions_mode_paper_only", "decisions", "mode = 'paper'")
    op.drop_column("decisions", "execution_account_id")
