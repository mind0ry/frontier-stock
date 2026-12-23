"""주문 실행: 접수된 주문을 증권사에 보내고 체결을 장부에 반영한다. 한 시점에 하나의 worker만 호출해야 한다.

보내기 전에 submitting을 커밋한다. 응답을 못 받거나 그 사이 죽으면 다시 보내지 않고 client_order_id로 조회해 대조한다.
"""

import logging
import uuid
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from frontier_execution import events
from frontier_execution.audit import record
from frontier_execution.brokers.base import Broker, BrokerRejected, BrokerUnavailable, NewOrder
from frontier_execution.config import Settings
from frontier_execution.orders.ledger import apply_fill
from frontier_execution.orders.service import get_account, get_intent, kill_switch
from frontier_execution.storage.models import OrderIntent

logger = logging.getLogger("execution.orders")
ACTOR = "worker"
SessionFactory = Callable[[], Session]


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _finish(session: Session, intent: OrderIntent, status: str, error: str | None = None) -> None:
    intent.status, intent.error, intent.finished_at = status, error, _now()
    record(session, f"intent_{status}", ACTOR, intent.id, **({"error": error} if error else {}))
    session.flush()
    session.refresh(intent)  # 저장된 자릿수의 값을 이벤트에 쓴다
    events.order_finished(session, intent)


def _ids(sessions: SessionFactory, *statuses: str) -> list[uuid.UUID]:
    with sessions() as session:
        return list(session.scalars(select(OrderIntent.id).where(OrderIntent.status.in_(statuses))
                                    .order_by(OrderIntent.created_at)))


def _start_submission(session: Session, intent_id: uuid.UUID, settings: Settings) -> NewOrder | None:
    """전송 직전 확인. 접수 뒤에 상황이 바뀌었으면 보내지 않고 취소한다."""
    # 잠금 순서는 어디서나 긴급 정지 → 계좌 → 주문이다. 긴급 정지를 켜는 요청은 진행 중인 전송 시작과 겹치지 않는다
    switch = kill_switch(session, lock=True)
    account = get_account(session, get_intent(session, intent_id).account_id, lock=True)
    intent = get_intent(session, intent_id, lock=True)
    if intent.status != "accepted":
        return None
    reason = None
    if switch.engaged:
        reason = "kill switch engaged before submission"
    elif intent.side == "buy" and account.blocked_reason:
        reason = f"account blocked before submission: {account.blocked_reason}"
    elif _now() - intent.created_at > timedelta(seconds=settings.accept_ttl_seconds):
        reason = "expired before submission"
    if reason:
        _finish(session, intent, "cancelled", reason)
        session.commit()
        return None
    intent.status, intent.submitted_at = "submitting", _now()
    record(session, "intent_submitting", ACTOR, intent.id)
    session.commit()
    return NewOrder(str(intent.id), account.id, intent.instrument_id, intent.side, intent.quantity, intent.limit_price,
                    # 검증에 쓴 시세 그대로 넘긴다
                    market_price=Decimal(intent.quote["price"]),
                    avg_volume=Decimal(volume) if (volume := intent.quote.get("avg_volume")) else None)


def submit_accepted(sessions: SessionFactory, broker: Broker, settings: Settings) -> int:
    count = 0
    for intent_id in _ids(sessions, "accepted"):
        with sessions() as session:
            order = _start_submission(session, intent_id, settings)
        if order is None:
            continue
        count += 1
        try:
            broker.submit(order)
            status, error = "submitted", None
        except BrokerRejected as exc:
            status, error = "broker_rejected", str(exc)
        except BrokerUnavailable as exc:
            logger.warning("intent %s: submission result unknown: %s", intent_id, exc)
            continue
        with sessions() as session:
            intent = get_intent(session, intent_id, lock=True)
            if error:
                _finish(session, intent, status, error)
            else:
                intent.status = status
                record(session, "intent_submitted", ACTOR, intent.id)
            session.commit()
    return count


def sync_open(sessions: SessionFactory, broker: Broker, settings: Settings) -> int:
    """보낸 주문을 증권사 기록과 맞춘다. 결과를 모르는 submitting 주문도 여기서 풀린다. 반환: 새로 반영한 체결 수."""
    applied = 0
    for intent_id in _ids(sessions, "submitting", "submitted", "partially_filled"):
        with sessions() as session:
            intent = get_intent(session, intent_id)
            cancel = intent.cancel_requested and intent.status != "submitting"
        try:
            if cancel:
                broker.cancel(str(intent_id))
            order = broker.get_order(str(intent_id))
        except BrokerUnavailable as exc:
            logger.warning("intent %s: cannot query broker: %s", intent_id, exc)
            continue
        with sessions() as session:
            account = get_account(session, intent.account_id, lock=True)
            intent = get_intent(session, intent_id, lock=True)
            if order is None:
                if intent.status == "submitting":
                    # 늦게 도착할 수 있으므로 여유를 둔 뒤 끝낸다. 다시 보내지는 않는다
                    if _now() - intent.submitted_at > timedelta(seconds=settings.submit_grace_seconds):
                        _finish(session, intent, "not_at_broker", "submission not confirmed; not resent")
                elif account.blocked_reason is None:
                    account.blocked_reason = f"broker lost submitted order {intent_id}"
                    record(session, "account_blocked", ACTOR, account.id, reason=account.blocked_reason)
                    events.account_blocked(session, account)
                session.commit()
                continue
            for fill in order.fills:
                if apply_fill(session, account, intent, fill):
                    applied += 1
                    record(session, "fill_applied", ACTOR, intent.id, fill_id=fill.fill_id, quantity=fill.quantity,
                           price=str(fill.price))
            if order.status in ("filled", "cancelled"):
                _finish(session, intent, order.status, order.reason)
            else:
                intent.status = "partially_filled" if intent.filled_quantity else "submitted"
            session.commit()
    return applied


def run_cycle(sessions: SessionFactory, broker: Broker, settings: Settings) -> bool:
    """이전 주문을 먼저 정리하고 새 주문을 보낸 뒤 결과를 바로 반영한다. 반환: 한 일이 있었는지."""
    applied = sync_open(sessions, broker, settings)
    submitted = submit_accepted(sessions, broker, settings)
    if submitted:
        applied += sync_open(sessions, broker, settings)
    return bool(applied or submitted)
