"""뉴스·공시 스키마: news_items, news_item_instruments. market_events는 하루에 여러 건을 구분하도록 dedupe_key를 추가한다.

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-22
"""

import sqlalchemy as sa
from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None

_KEY = ["type", "instrument_id", "trade_date", "data_source"]


def upgrade() -> None:
    op.create_table(
        "news_items",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("source", sa.String(50), nullable=False),
        sa.Column("external_id", sa.String(1000), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("url", sa.Text(), nullable=False),
        sa.Column("publisher", sa.String(100), nullable=False),
        sa.Column("category", sa.String(30)),
        sa.Column("case_id", sa.Uuid(), nullable=False, index=True),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=False, index=True),
        sa.Column("date_only", sa.Boolean(), nullable=False),
        sa.Column("available_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("synthetic", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("source", "external_id", name="uq_news_items_source_external"),
        sa.CheckConstraint("kind IN ('disclosure','news')", name="ck_news_items_kind"),
    )
    op.create_table(
        "news_item_instruments",
        sa.Column("item_id", sa.Uuid(), sa.ForeignKey("news_items.id"), primary_key=True),
        sa.Column("instrument_id", sa.String(40), sa.ForeignKey("instruments.instrument_id"), primary_key=True, index=True),
    )
    op.add_column("market_events", sa.Column("dedupe_key", sa.String(100), nullable=False, server_default=""))
    op.drop_constraint("uq_market_events_key", "market_events", type_="unique")
    op.create_unique_constraint("uq_market_events_key", "market_events", [*_KEY, "dedupe_key"])


def downgrade() -> None:
    # 뉴스·공시 이벤트가 하루 2건 이상 저장돼 있으면 제약을 되돌릴 수 없어 실패한다 (데이터를 임의로 지우지 않는다).
    op.drop_constraint("uq_market_events_key", "market_events", type_="unique")
    op.create_unique_constraint("uq_market_events_key", "market_events", _KEY)
    op.drop_column("market_events", "dedupe_key")
    op.drop_table("news_item_instruments")
    op.drop_table("news_items")
