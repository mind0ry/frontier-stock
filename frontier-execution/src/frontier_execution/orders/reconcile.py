"""계좌 대조: 우리 장부의 현금·보유를 증권사 잔고와 비교하고, 다르면 매수를 막는다. 차이를 자동으로 고치지는 않는다."""

import logging
import uuid
from collections.abc import Callable
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from frontier_execution import events
from frontier_execution.audit import record
from frontier_execution.brokers.base import Balance, Broker, BrokerUnavailable
from frontier_execution.errors import Conflict, DomainError, UpstreamError
from frontier_execution.orders.service import OPEN, get_account, positions
from frontier_execution.storage.models import Account, OrderIntent

logger = logging.getLogger("execution.reconcile")


def difference(session: Session, account: Account, balance: Balance) -> str | None:
    held = {p.instrument_id: p.quantity for p in positions(session, account.id)}
    parts = [f"{key}: ledger {held.get(key, 0)}, broker {balance.positions.get(key, 0)}"
             for key in sorted(held.keys() | balance.positions.keys()) if held.get(key, 0) != balance.positions.get(key, 0)]
    if account.cash != balance.cash:
        parts.append(f"cash: ledger {account.cash.normalize():f}, broker {balance.cash.normalize():f}")
    return "; ".join(parts) or None


def reconcile_account(session: Session, broker: Broker, account_id: uuid.UUID) -> str:
    """반환: matched | mismatch | inconclusive(미체결 주문이 있어 판단 보류)."""
    # 증권사 응답이 늦어도 주문 접수가 막히지 않도록 계좌를 잠그기 전에 조회한다.
    # 장부는 이 함수를 부르는 worker만 바꾸므로 그 사이 어긋나지 않는다
    balance = broker.balance(account_id)
    account = get_account(session, account_id, lock=True)
    diff = difference(session, account, balance)
    if diff is None:
        account.reconciled_at = datetime.now(timezone.utc)
        session.commit()
        return "matched"
    in_flight = session.scalar(select(OrderIntent.id).where(
        OrderIntent.account_id == account_id, OrderIntent.status.in_(OPEN)).limit(1))
    if in_flight is not None:
        session.rollback()
        return "inconclusive"
    if account.blocked_reason is None:
        account.blocked_reason = f"reconciliation mismatch: {diff}"[:1000]
        record(session, "account_blocked", "worker", account_id, reason=account.blocked_reason)
        events.account_blocked(session, account)
        logger.error("account %s blocked: %s", account_id, diff)
    session.commit()
    return "mismatch"


def reconcile_all(sessions: Callable[[], Session], broker: Broker) -> dict[str, int]:
    with sessions() as session:
        ids = list(session.scalars(select(Account.id).where(Account.mode == "broker_mock")))
    counts: dict[str, int] = {}
    for account_id in ids:
        try:
            with sessions() as session:
                result = reconcile_account(session, broker, account_id)
        except BrokerUnavailable as exc:
            logger.warning("account %s: cannot reconcile: %s", account_id, exc)
            result = "unavailable"
        counts[result] = counts.get(result, 0) + 1
    return counts


def unblock(session: Session, broker: Broker, account_id: uuid.UUID, actor: str, reason: str) -> Account:
    """CEO만, 장부와 증권사 잔고가 다시 일치할 때만 차단을 푼다."""
    if actor != "ceo":
        raise DomainError("only ceo can unblock an account")
    if get_account(session, account_id).blocked_reason is None:
        raise Conflict("account is not blocked")
    session.rollback()
    try:
        balance = broker.balance(account_id)
    except BrokerUnavailable as exc:
        raise UpstreamError(f"broker unavailable: {exc}") from exc
    account = get_account(session, account_id, lock=True)
    diff = difference(session, account, balance)
    if diff:
        raise Conflict(f"still mismatched: {diff}")
    record(session, "account_unblocked", actor, account_id, reason=reason, was=account.blocked_reason)
    account.blocked_reason = None
    session.commit()
    return account
