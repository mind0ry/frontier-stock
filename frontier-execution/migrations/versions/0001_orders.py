"""계좌·위험 정책·주문 의도·체결·긴급 정지·감사 기록과 시뮬레이션 증권사 테이블을 만든다. 감사 기록은 트리거로 수정·삭제를 막는다.

Revision ID: 0001
Revises: 
Create Date: 2026-12-23 11:32:25.142314
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = '0001'
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('accounts',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('name', sa.String(length=100), nullable=False),
    sa.Column('mode', sa.String(length=20), nullable=False),
    sa.Column('currency', sa.String(length=3), nullable=False),
    sa.Column('initial_cash', sa.Numeric(precision=20, scale=6), nullable=False),
    sa.Column('cash', sa.Numeric(precision=20, scale=6), nullable=False),
    sa.Column('allow_synthetic', sa.Boolean(), nullable=False),
    sa.Column('blocked_reason', sa.Text(), nullable=True),
    sa.Column('reconciled_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('name')
    )
    op.create_table('audit_log',
    sa.Column('id', sa.BigInteger(), sa.Identity(always=False), nullable=False),
    sa.Column('event', sa.String(length=50), nullable=False),
    sa.Column('actor', sa.String(length=50), nullable=False),
    sa.Column('subject', sa.String(length=100), nullable=True),
    sa.Column('detail', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_audit_log_subject'), 'audit_log', ['subject'], unique=False)
    op.create_table('kill_switch',
    sa.Column('id', sa.Integer(), autoincrement=False, nullable=False),
    sa.Column('engaged', sa.Boolean(), nullable=False),
    sa.Column('actor', sa.String(length=50), nullable=False),
    sa.Column('reason', sa.Text(), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_table('risk_policies',
    sa.Column('version', sa.Integer(), sa.Identity(always=False), nullable=False),
    sa.Column('currency', sa.String(length=3), nullable=False),
    sa.Column('max_order_amount', sa.Numeric(precision=20, scale=6), nullable=False),
    sa.Column('max_position_amount', sa.Numeric(precision=20, scale=6), nullable=False),
    sa.Column('max_daily_loss', sa.Numeric(precision=20, scale=6), nullable=False),
    sa.Column('max_daily_buy_orders', sa.Integer(), nullable=False),
    sa.Column('max_quote_age_days', sa.Integer(), nullable=False),
    sa.Column('require_market_hours', sa.Boolean(), nullable=False),
    sa.Column('approved_by', sa.String(length=50), nullable=False),
    sa.Column('note', sa.Text(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.PrimaryKeyConstraint('version')
    )
    op.create_index(op.f('ix_risk_policies_currency'), 'risk_policies', ['currency'], unique=False)
    op.create_table('sim_accounts',
    sa.Column('account_id', sa.Uuid(), nullable=False),
    sa.Column('initial_cash', sa.Numeric(precision=20, scale=6), nullable=False),
    sa.PrimaryKeyConstraint('account_id')
    )
    op.create_table('sim_orders',
    sa.Column('client_order_id', sa.String(length=64), nullable=False),
    sa.Column('account_id', sa.Uuid(), nullable=False),
    sa.Column('instrument_id', sa.String(length=40), nullable=False),
    sa.Column('side', sa.String(length=4), nullable=False),
    sa.Column('quantity', sa.BigInteger(), nullable=False),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('limit_price', sa.Numeric(precision=20, scale=6), nullable=True),
    sa.Column('market_price', sa.Numeric(precision=20, scale=6), nullable=False),
    sa.PrimaryKeyConstraint('client_order_id')
    )
    op.create_index(op.f('ix_sim_orders_account_id'), 'sim_orders', ['account_id'], unique=False)
    op.create_table('order_intents',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('idempotency_key', sa.String(length=200), nullable=False),
    sa.Column('request_hash', sa.String(length=64), nullable=False),
    sa.Column('account_id', sa.Uuid(), nullable=False),
    sa.Column('instrument_id', sa.String(length=40), nullable=False),
    sa.Column('side', sa.String(length=4), nullable=False),
    sa.Column('quantity', sa.BigInteger(), nullable=False),
    sa.Column('limit_price', sa.Numeric(precision=20, scale=6), nullable=True),
    sa.Column('policy_version', sa.Integer(), nullable=False),
    sa.Column('strategy_version', sa.String(length=100), nullable=False),
    sa.Column('client_ref', sa.String(length=200), nullable=True),
    sa.Column('trace_id', sa.String(length=64), nullable=True),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('violations', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('quote', postgresql.JSONB(none_as_null=True, astext_type=sa.Text()), nullable=True),
    sa.Column('reserve_price', sa.Numeric(precision=20, scale=6), nullable=True),
    sa.Column('filled_quantity', sa.BigInteger(), nullable=False),
    sa.Column('cancel_requested', sa.Boolean(), nullable=False),
    sa.Column('error', sa.Text(), nullable=True),
    sa.Column('submitted_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('finished_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['account_id'], ['accounts.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('idempotency_key')
    )
    op.create_index(op.f('ix_order_intents_account_id'), 'order_intents', ['account_id'], unique=False)
    op.create_index(op.f('ix_order_intents_status'), 'order_intents', ['status'], unique=False)
    op.create_table('positions',
    sa.Column('account_id', sa.Uuid(), nullable=False),
    sa.Column('instrument_id', sa.String(length=40), nullable=False),
    sa.Column('quantity', sa.BigInteger(), nullable=False),
    sa.Column('avg_price', sa.Numeric(precision=20, scale=6), nullable=False),
    sa.ForeignKeyConstraint(['account_id'], ['accounts.id'], ),
    sa.PrimaryKeyConstraint('account_id', 'instrument_id')
    )
    op.create_table('sim_fills',
    sa.Column('id', sa.String(length=100), nullable=False),
    sa.Column('client_order_id', sa.String(length=64), nullable=False),
    sa.Column('quantity', sa.BigInteger(), nullable=False),
    sa.Column('price', sa.Numeric(precision=20, scale=6), nullable=False),
    sa.Column('fee', sa.Numeric(precision=20, scale=6), nullable=False),
    sa.Column('tax', sa.Numeric(precision=20, scale=6), nullable=False),
    sa.Column('filled_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['client_order_id'], ['sim_orders.client_order_id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_sim_fills_client_order_id'), 'sim_fills', ['client_order_id'], unique=False)
    op.create_table('fills',
    sa.Column('broker_fill_id', sa.String(length=100), nullable=False),
    sa.Column('intent_id', sa.Uuid(), nullable=False),
    sa.Column('quantity', sa.BigInteger(), nullable=False),
    sa.Column('price', sa.Numeric(precision=20, scale=6), nullable=False),
    sa.Column('fee', sa.Numeric(precision=20, scale=6), nullable=False),
    sa.Column('tax', sa.Numeric(precision=20, scale=6), nullable=False),
    sa.Column('realized_pnl', sa.Numeric(precision=20, scale=6), nullable=False),
    sa.Column('filled_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['intent_id'], ['order_intents.id'], ),
    sa.PrimaryKeyConstraint('broker_fill_id')
    )
    op.create_index(op.f('ix_fills_intent_id'), 'fills', ['intent_id'], unique=False)
    op.execute("INSERT INTO kill_switch (id, engaged, actor, reason) VALUES (1, false, 'migration', 'initial state')")
    op.execute("""
        CREATE FUNCTION audit_log_append_only() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN RAISE EXCEPTION 'audit_log is append-only'; END $$
    """)
    op.execute("CREATE TRIGGER audit_log_no_change BEFORE UPDATE OR DELETE ON audit_log "
               "FOR EACH ROW EXECUTE FUNCTION audit_log_append_only()")


def downgrade() -> None:
    op.drop_index(op.f('ix_fills_intent_id'), table_name='fills')
    op.drop_table('fills')
    op.drop_index(op.f('ix_sim_fills_client_order_id'), table_name='sim_fills')
    op.drop_table('sim_fills')
    op.drop_table('positions')
    op.drop_index(op.f('ix_order_intents_status'), table_name='order_intents')
    op.drop_index(op.f('ix_order_intents_account_id'), table_name='order_intents')
    op.drop_table('order_intents')
    op.drop_index(op.f('ix_sim_orders_account_id'), table_name='sim_orders')
    op.drop_table('sim_orders')
    op.drop_table('sim_accounts')
    op.drop_index(op.f('ix_risk_policies_currency'), table_name='risk_policies')
    op.drop_table('risk_policies')
    op.drop_table('kill_switch')
    op.drop_index(op.f('ix_audit_log_subject'), table_name='audit_log')
    op.drop_table('audit_log')
    op.execute('DROP FUNCTION audit_log_append_only()')
    op.drop_table('accounts')
