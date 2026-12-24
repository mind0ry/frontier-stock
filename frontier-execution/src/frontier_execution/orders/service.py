"""주문 의도 접수: 시세·거래일을 직접 확인하고 계좌를 잠근 채 위험 규칙을 적용해 결과를 저장한다.
증권사 전송은 worker(executor.py)가 한다."""

import hashlib
import json
import uuid
from collections.abc import Sequence
from dataclasses import replace
from datetime import datetime, time, timezone
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from frontier_execution import events
from frontier_execution.api.schemas import AccountCreate, IntentCreate, PolicyCreate
from frontier_execution.audit import record
from frontier_execution.brokers.base import Broker
from frontier_execution.clients.analytics import MarketData
from frontier_execution.config import Settings
from frontier_execution.errors import Conflict, DomainError, NotFound
from frontier_execution.risk import rules
from frontier_execution.storage.models import Account, Fill, KillSwitch, OrderIntent, Position, RiskPolicy

OPEN = ("accepted", "submitting", "submitted", "partially_filled")


def _now() -> datetime:
    return datetime.now(timezone.utc)


# ---------- 계좌·정책·긴급 정지 ----------


def create_account(session: Session, data: AccountCreate, broker: Broker, settings: Settings) -> Account:
    if data.allow_synthetic and not settings.allow_synthetic_quotes:
        raise DomainError("synthetic quotes are disabled in this environment")
    if session.scalar(select(Account).where(Account.name == data.name)) is not None:
        raise Conflict(f"account {data.name} already exists")
    account = Account(id=uuid.uuid4(), cash=data.initial_cash, **data.model_dump())
    if data.mode == "broker_mock":
        broker.open_account(account.id, data.initial_cash)
    session.add(account)
    record(session, "account_created", "api", account.id, mode=data.mode)
    session.commit()
    return account


def get_account(session: Session, account_id: uuid.UUID, lock: bool = False) -> Account:
    account = session.get(Account, account_id, with_for_update=lock, populate_existing=True)
    if account is None:
        raise NotFound(f"account {account_id} not found")
    return account


def list_accounts(session: Session) -> Sequence[Account]:
    return session.scalars(select(Account).order_by(Account.created_at, Account.id)).all()


def positions(session: Session, account_id: uuid.UUID) -> Sequence[Position]:
    return session.scalars(select(Position).where(Position.account_id == account_id, Position.quantity != 0)
                           .order_by(Position.instrument_id)).all()


def create_policy(session: Session, data: PolicyCreate) -> RiskPolicy:
    policy = RiskPolicy(**data.model_dump())
    session.add(policy)
    session.flush()
    record(session, "policy_activated", data.approved_by, policy.version, currency=data.currency)
    session.commit()
    session.refresh(policy)
    return policy


def active_policy(session: Session, currency: str) -> RiskPolicy | None:
    return session.scalar(select(RiskPolicy).where(RiskPolicy.currency == currency)
                          .order_by(RiskPolicy.version.desc()).limit(1))


def kill_switch(session: Session, lock: bool = False) -> KillSwitch:
    return session.get_one(KillSwitch, 1, with_for_update=lock, populate_existing=True)


def set_kill_switch(session: Session, engaged: bool, actor: str, reason: str) -> KillSwitch:
    """켜는 것은 누구나, 끄는 것은 CEO만 할 수 있다."""
    if not engaged and actor != "ceo":
        raise DomainError("only ceo can release the kill switch")
    switch = kill_switch(session, lock=True)
    switch.engaged, switch.actor, switch.reason = engaged, actor, reason
    record(session, "kill_switch_engaged" if engaged else "kill_switch_released", actor, reason=reason)
    session.commit()
    session.refresh(switch)
    return switch


# ---------- 주문 의도 ----------


def _fingerprint(data: IntentCreate) -> str:
    return hashlib.sha256(json.dumps(data.model_dump(mode="json"), sort_keys=True).encode()).hexdigest()


def _existing(session: Session, key: str, fingerprint: str) -> OrderIntent | None:
    intent = session.scalar(select(OrderIntent).where(OrderIntent.idempotency_key == key))
    if intent is not None and intent.request_hash != fingerprint:
        raise Conflict("Idempotency-Key was used with a different request")
    return intent


def _state(session: Session, account: Account, instrument_id: str, side: str, quote: rules.Quote | None,
           is_session: bool | None, settings: Settings, now: datetime) -> rules.State:
    open_intents = session.scalars(
        select(OrderIntent).where(OrderIntent.account_id == account.id, OrderIntent.status.in_(OPEN))).all()
    pending = [(i, (i.reserve_price or Decimal(0)) * (i.quantity - i.filled_quantity)) for i in open_intents if i.side == "buy"]
    same = [i for i in open_intents if i.instrument_id == instrument_id]
    position = session.get(Position, (account.id, instrument_id), populate_existing=True)
    held = position.quantity if position else 0
    tz = rules.MARKET_HOURS[rules.CURRENCY_CALENDAR[account.currency]][0]
    day_start = datetime.combine(now.astimezone(tz).date(), time(0), tzinfo=tz)
    buys = session.scalar(select(func.count()).select_from(OrderIntent).where(
        OrderIntent.account_id == account.id, OrderIntent.side == "buy", OrderIntent.status != "rejected",
        OrderIntent.created_at >= day_start))
    pnl = session.scalar(select(func.coalesce(func.sum(Fill.realized_pnl), 0)).join(OrderIntent, OrderIntent.id == Fill.intent_id)
                         .where(OrderIntent.account_id == account.id, Fill.filled_at >= day_start))
    return rules.State(
        now=now, currency=account.currency, kill_switch=kill_switch(session).engaged, blocked_reason=account.blocked_reason,
        available_cash=account.cash - sum((amount for _, amount in pending), Decimal(0)),
        held=held, sellable=held - sum(i.quantity - i.filled_quantity for i in same if i.side == "sell"),
        pending_buy_amount=sum((amount for i, amount in pending if i.instrument_id == instrument_id), Decimal(0)),
        same_side_open=any(i.side == side for i in same),
        unresolved_order=any(i.status == "submitting" and (now - i.submitted_at).total_seconds() > settings.submit_grace_seconds
                             for i in open_intents),
        buys_today=buys, realized_loss_today=max(Decimal(0), -pnl),
        allow_synthetic=account.allow_synthetic and settings.allow_synthetic_quotes, quote=quote, is_session=is_session,
    )


def _total_loss(session: Session, account: Account, quotes: dict[str, rules.Quote | None], max_age_days: int,
                synthetic: bool, now: datetime) -> Decimal | None:
    """시작 금액 - (현금 + 보유 평가액). 믿을 수 있는 시세가 없는 보유 종목이 하나라도 있으면 None."""
    equity = account.cash
    for position in positions(session, account.id):
        quote, exchange = quotes.get(position.instrument_id), rules.exchange_of(position.instrument_id)
        if quote is None or exchange is None or quote.currency != account.currency or (quote.synthetic and not synthetic) \
                or not 0 <= rules.quote_age(quote, exchange[1], now) <= max_age_days:
            return None
        equity += quote.price * position.quantity
    return account.initial_cash - equity


def create_intent(
    session: Session, data: IntentCreate, idempotency_key: str, market: MarketData, settings: Settings,
    trace_id: str | None = None, now: datetime | None = None,
) -> tuple[OrderIntent, bool]:
    """반환: (주문 의도, 새로 만들었는지). 검증에 실패해도 rejected로 저장해 근거를 남긴다."""
    fingerprint = _fingerprint(data)
    if (existing := _existing(session, idempotency_key, fingerprint)) is not None:
        return existing, False
    account = get_account(session, data.account_id)
    # 네트워크 조회는 계좌를 잠그기 전에 끝낸다
    synthetic = account.allow_synthetic and settings.allow_synthetic_quotes
    policy = active_policy(session, account.currency)
    # 총손실 한도가 있으면 보유 종목의 시세도 필요하다
    valued = policy is not None and policy.max_total_loss is not None and data.side == "buy"
    held = {p.instrument_id for p in positions(session, account.id)} if valued else set()
    session.rollback()
    now = now or _now()
    exchange = rules.exchange_of(data.instrument_id)
    quote = market.quote(data.instrument_id, synthetic) if exchange else None
    quotes = {data.instrument_id: quote, **{i: market.quote(i, synthetic) for i in sorted(held - {data.instrument_id})}}
    is_session = None
    if exchange:
        is_session = market.is_session(exchange[1], now.astimezone(rules.MARKET_HOURS[exchange[1]][0]).date())

    # 같은 계좌의 접수는 잠금으로 한 줄로 세워 현금·보유를 두 번 쓰지 못하게 한다
    account = get_account(session, data.account_id, lock=True)
    if (existing := _existing(session, idempotency_key, fingerprint)) is not None:
        return existing, False
    policy = active_policy(session, account.currency)
    limits = rules.Limits(policy.version, policy.max_order_amount, policy.max_position_amount, policy.max_daily_loss,
                          policy.max_daily_buy_orders, policy.max_quote_age_days, policy.require_market_hours,
                          policy.max_volume_ratio, policy.max_total_loss) if policy else None
    state = _state(session, account, data.instrument_id, data.side, quote, is_session, settings, now)
    if limits and limits.max_total_loss is not None:
        state = replace(state, total_loss=_total_loss(session, account, quotes, limits.max_quote_age_days, synthetic, now))
    violations = rules.check(
        rules.Request(data.instrument_id, data.side, data.quantity, data.limit_price, data.policy_version), limits, state)
    status = "rejected" if violations else ("shadowed" if account.mode == "shadow" else "accepted")
    intent = OrderIntent(
        id=uuid.uuid4(), idempotency_key=idempotency_key, request_hash=fingerprint, trace_id=trace_id, status=status,
        violations=violations, created_at=now, finished_at=None if status == "accepted" else now, filled_quantity=0,
        cancel_requested=False, reserve_price=rules.reserve_price(data.limit_price, quote) if quote else None,
        quote={"price": str(quote.price), "currency": quote.currency, "trade_date": quote.trade_date.isoformat(),
               "source": quote.source, "synthetic": quote.synthetic,
               "avg_volume": None if quote.avg_volume is None else str(quote.avg_volume)} if quote else None,
        **data.model_dump(),
    )
    session.add(intent)
    try:
        session.flush()
    except IntegrityError as exc:
        # 다른 계좌의 요청이 같은 키를 동시에 썼다 (같은 계좌라면 위의 잠금에서 걸러진다)
        session.rollback()
        raise Conflict("Idempotency-Key was used with a different request") from exc
    record(session, f"intent_{status}", "api", intent.id, codes=[v["code"] for v in violations])
    if intent.finished_at:
        events.order_finished(session, intent)
    session.commit()
    return intent, True


def get_intent(session: Session, intent_id: uuid.UUID, lock: bool = False) -> OrderIntent:
    intent = session.get(OrderIntent, intent_id, with_for_update=lock, populate_existing=True)
    if intent is None:
        raise NotFound(f"order intent {intent_id} not found")
    return intent


def list_intents(session: Session, account_id: uuid.UUID | None, status: str | None, limit: int) -> Sequence[OrderIntent]:
    query = select(OrderIntent).order_by(OrderIntent.created_at.desc()).limit(limit)
    if account_id:
        query = query.where(OrderIntent.account_id == account_id)
    if status:
        query = query.where(OrderIntent.status == status)
    return session.scalars(query).all()


def request_cancel(session: Session, intent_id: uuid.UUID, actor: str) -> OrderIntent:
    """아직 보내지 않은 주문은 바로 취소하고, 보낸 주문은 worker가 증권사에 취소를 요청한다."""
    intent = get_intent(session, intent_id, lock=True)
    if intent.status not in OPEN:
        raise Conflict(f"order intent is already {intent.status}")
    intent.cancel_requested = True
    if intent.status == "accepted":
        intent.status, intent.finished_at = "cancelled", _now()
        events.order_finished(session, intent)
    record(session, "cancel_requested", actor, intent.id)
    session.commit()
    return intent
