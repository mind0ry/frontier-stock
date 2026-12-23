"""core로 보내는 이벤트: 상태 변경과 같은 트랜잭션에서 대기열에 넣고, 전달 프로세스가 `POST /api/v1/events`로 보낸다.

계약: contracts/events/execution-event-v1.schema.json. 중복 전달될 수 있으므로 수신 측은 event_id로 중복을 제거한다.
"""

import logging
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from frontier_execution.storage.models import Account, EventOutbox, OrderIntent

logger = logging.getLogger("execution.events")
MAX_ATTEMPTS = 20
BACKOFF_BASE_SECONDS = 2
BACKOFF_MAX_SECONDS = 1800
# 설정 오류나 일시적 거절일 수 있어 다시 시도하는 4xx
RETRYABLE_4XX = {401, 403, 404, 408, 429}


def _enqueue(session: Session, type_: str, payload: dict[str, Any], instrument_id: str | None = None,
             synthetic: bool = False, trace_id: str | None = None) -> None:
    event_id = uuid.uuid4()
    session.add(EventOutbox(event_id=event_id, status="pending", attempts=0, payload={
        "event_id": str(event_id), "schema_version": "1", "source_service": "execution", "type": type_,
        "instrument_id": instrument_id, "occurred_at": datetime.now(timezone.utc).isoformat(), "synthetic": synthetic,
        "payload": payload, "trace_id": trace_id}))


def order_finished(session: Session, intent: OrderIntent) -> None:
    price = intent.avg_fill_price
    _enqueue(session, "order_finished", {
        "order_id": str(intent.id), "account_id": str(intent.account_id), "client_ref": intent.client_ref,
        "side": intent.side, "quantity": intent.quantity, "status": intent.status, "filled_quantity": intent.filled_quantity,
        "avg_fill_price": None if price is None else format(price.normalize(), "f"), "error": intent.error,
        "violations": intent.violations,
    }, intent.instrument_id, bool(intent.quote and intent.quote["synthetic"]), intent.trace_id)


def account_blocked(session: Session, account: Account) -> None:
    _enqueue(session, "account_blocked",
             {"account_id": str(account.id), "account_name": account.name, "reason": account.blocked_reason},
             synthetic=account.allow_synthetic)


def publish_batch(session: Session, client: httpx.Client, limit: int = 50) -> dict[str, int]:
    """대기 이벤트를 전달한다. 반환: 결과별 건수."""
    now = datetime.now(timezone.utc)
    messages = session.scalars(
        select(EventOutbox).where(EventOutbox.status == "pending", EventOutbox.next_attempt_at <= now)
        .order_by(EventOutbox.created_at).limit(limit).with_for_update(skip_locked=True)
    ).all()
    counts = {"sent": 0, "retry": 0, "failed": 0}
    for message in messages:
        message.attempts += 1
        try:
            response = client.post("/api/v1/events", json=message.payload,
                                   headers={"X-Request-ID": message.payload["trace_id"] or str(message.event_id)})
            code, error = response.status_code, f"{response.status_code}: {response.text[:500]}"
        except httpx.HTTPError as exc:
            code, error = None, type(exc).__name__
        if code is not None and 200 <= code < 300:
            message.status, message.sent_at, message.last_error, result = "sent", now, None, "sent"
        elif (code is not None and 400 <= code < 500 and code not in RETRYABLE_4XX) or message.attempts >= MAX_ATTEMPTS:
            message.status, message.last_error, result = "failed", error, "failed"
            logger.error("event %s not delivered: %s", message.event_id, error)
        else:
            delay = min(BACKOFF_BASE_SECONDS * 2 ** (message.attempts - 1), BACKOFF_MAX_SECONDS)
            message.next_attempt_at, message.last_error, result = now + timedelta(seconds=delay), error, "retry"
        counts[result] += 1
    session.commit()
    return counts
