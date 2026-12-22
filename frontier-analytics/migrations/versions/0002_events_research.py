"""이벤트·연구 스키마: ingestion_runs.events_detected, market_events, outbox_messages, backtest_runs, paper_accounts·paper_positions·paper_orders.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-22
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

MONEY = sa.Numeric(20, 6)


def upgrade() -> None:
    op.add_column("ingestion_runs", sa.Column("events_detected", sa.Integer(), nullable=False, server_default="0"))

    op.create_table(
        "market_events",
        sa.Column("event_id", sa.Uuid(), primary_key=True),
        sa.Column("type", sa.String(50), nullable=False),
        sa.Column("instrument_id", sa.String(40), sa.ForeignKey("instruments.instrument_id"), nullable=False),
        sa.Column("trade_date", sa.Date(), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("available_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("data_source", sa.String(50), nullable=False),
        sa.Column("synthetic", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("payload", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("trace_id", sa.String(64)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("type", "instrument_id", "trade_date", "data_source", name="uq_market_events_key"),
    )
    op.create_index("ix_market_events_type", "market_events", ["type"])
    op.create_index("ix_market_events_instrument_id", "market_events", ["instrument_id"])

    op.create_table(
        "outbox_messages",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("event_id", sa.Uuid(), sa.ForeignKey("market_events.event_id"), nullable=False),
        sa.Column("destination", sa.String(50), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("next_attempt_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("last_error", sa.Text()),
        sa.Column("sent_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("status IN ('pending','sent','failed')", name="ck_outbox_status"),
    )
    op.create_index("ix_outbox_messages_event_id", "outbox_messages", ["event_id"])
    op.create_index("ix_outbox_messages_status", "outbox_messages", ["status"])
    op.execute("CREATE INDEX ix_outbox_pending ON outbox_messages (next_attempt_at) WHERE status = 'pending'")

    op.create_table(
        "backtest_runs",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("strategy", sa.String(50), nullable=False),
        sa.Column("strategy_version", sa.String(20), nullable=False),
        sa.Column("params", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("instrument_id", sa.String(40), nullable=False),
        sa.Column("start", sa.Date(), nullable=False),
        sa.Column("end", sa.Date(), nullable=False),
        sa.Column("data_source", sa.String(50), nullable=False),
        sa.Column("synthetic", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("initial_cash", MONEY, nullable=False),
        sa.Column("costs", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("metrics", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("benchmark_metrics", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("equity", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("trades", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("error", sa.Text()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
    )
    op.create_index("ix_backtest_runs_strategy", "backtest_runs", ["strategy"])
    op.create_index("ix_backtest_runs_instrument_id", "backtest_runs", ["instrument_id"])

    op.create_table(
        "paper_accounts",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("name", sa.String(100), nullable=False, unique=True),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("initial_cash", MONEY, nullable=False),
        sa.Column("cash", MONEY, nullable=False),
        sa.Column("allow_synthetic", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("purpose", sa.Text()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("cash >= 0", name="ck_paper_accounts_cash"),
    )
    op.create_table(
        "paper_positions",
        sa.Column("account_id", sa.Uuid(), sa.ForeignKey("paper_accounts.id"), primary_key=True),
        sa.Column("instrument_id", sa.String(40), sa.ForeignKey("instruments.instrument_id"), primary_key=True),
        sa.Column("quantity", sa.BigInteger(), nullable=False),
        sa.Column("avg_price", MONEY, nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("quantity >= 0", name="ck_paper_positions_quantity"),
    )
    op.create_table(
        "paper_orders",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("account_id", sa.Uuid(), sa.ForeignKey("paper_accounts.id"), nullable=False),
        sa.Column("instrument_id", sa.String(40), nullable=False),
        sa.Column("side", sa.String(4), nullable=False),
        sa.Column("quantity", sa.BigInteger(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("fill_price", MONEY),
        sa.Column("fee", MONEY, nullable=False, server_default="0"),
        sa.Column("tax", MONEY, nullable=False, server_default="0"),
        sa.Column("price_date", sa.Date()),
        sa.Column("price_source", sa.String(50)),
        sa.Column("reject_reason", sa.Text()),
        sa.Column("idempotency_key", sa.String(200), unique=True),
        sa.Column("request_hash", sa.String(64), nullable=False),
        sa.Column("client_ref", sa.String(200)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("side IN ('buy','sell')", name="ck_paper_orders_side"),
        sa.CheckConstraint("status IN ('filled','rejected')", name="ck_paper_orders_status"),
        sa.CheckConstraint("quantity > 0", name="ck_paper_orders_quantity"),
    )
    op.create_index("ix_paper_orders_account_id", "paper_orders", ["account_id"])


def downgrade() -> None:
    op.drop_table("paper_orders")
    op.drop_table("paper_positions")
    op.drop_table("paper_accounts")
    op.drop_table("backtest_runs")
    op.drop_table("outbox_messages")
    op.drop_table("market_events")
    op.drop_column("ingestion_runs", "events_detected")
