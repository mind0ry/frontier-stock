"""outbox 전달: 대기 메시지를 SKIP LOCKED로 가져와 core `POST /api/v1/events`로 보낸다.

2xx → sent, 4xx(계약 위반 등) → 영구 failed, 5xx·연결 오류 → 지수 대기 후 재시도(최대 시도 초과 시 failed).
여러 publisher가 동시에 돌아도 같은 메시지를 동시에 보내지 않는다. 그래도 중복 전달은 가능하므로 core가 event_id로 중복 제거한다.
"""

import logging
from datetime import datetime, timedelta, timezone

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from frontier_analytics.events.models import MarketEvent, OutboxMessage
from frontier_analytics.events.service import to_contract

logger = logging.getLogger(__name__)

MAX_ATTEMPTS = 20
BACKOFF_BASE_SECONDS = 5
BACKOFF_MAX_SECONDS = 1800


def backoff(attempts: int) -> timedelta:
    return timedelta(seconds=min(BACKOFF_BASE_SECONDS * 2 ** max(attempts - 1, 0), BACKOFF_MAX_SECONDS))


def publish_batch(session: Session, client: httpx.Client, batch_size: int = 50) -> dict[str, int]:
    """대기 메시지 한 묶음을 전달한다. 반환: 결과별 건수."""
    now = datetime.now(timezone.utc)
    messages = session.scalars(
        select(OutboxMessage)
        .where(OutboxMessage.status == "pending", OutboxMessage.next_attempt_at <= now)
        .order_by(OutboxMessage.id)
        .limit(batch_size)
        .with_for_update(skip_locked=True)
    ).all()
    counts = {"sent": 0, "retry": 0, "failed": 0}
    for message in messages:
        event = session.get(MarketEvent, message.event_id)
        message.attempts += 1
        try:
            response = client.post(
                "/api/v1/events",
                json=message.payload or to_contract(event),
                headers={"X-Request-ID": event.trace_id or str(event.event_id)},
            )
            status_code, error = response.status_code, response.text[:500]
        except httpx.HTTPError as exc:
            status_code, error = None, repr(exc)
        if status_code is not None and 200 <= status_code < 300:
            message.status, message.sent_at, message.last_error = "sent", now, None
            counts["sent"] += 1
        elif status_code is not None and 400 <= status_code < 500:
            message.status, message.last_error = "failed", f"{status_code}: {error}"
            counts["failed"] += 1
            logger.error("outbox message %s rejected by %s: %s", message.id, message.destination, error)
        elif message.attempts >= MAX_ATTEMPTS:
            message.status, message.last_error = "failed", f"max attempts: {error}"
            counts["failed"] += 1
        else:
            message.next_attempt_at = now + backoff(message.attempts)
            message.last_error = f"{status_code}: {error}"
            counts["retry"] += 1
    session.commit()
    return counts
