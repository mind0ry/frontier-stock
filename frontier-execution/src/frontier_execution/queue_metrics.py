"""/metrics를 읽을 때 진행 중인 주문의 상태별 건수, 가장 오래된 대기 시간, 차단 계좌 수, 긴급 정지 여부를 갱신한다."""

from datetime import datetime, timezone

from sqlalchemy import func, select

from frontier_execution.db import _session_factory
from frontier_execution.observability import ACCOUNTS_BLOCKED, KILL_SWITCH, set_queue
from frontier_execution.orders.service import OPEN
from frontier_execution.storage.models import Account, EventOutbox, KillSwitch, OrderIntent

# 증권사에 보내졌다고 확인되지 않은 상태
_WAITING = ("accepted", "submitting")


def collect() -> None:
    with _session_factory()() as session:
        counts = dict(session.execute(select(OrderIntent.status, func.count()).group_by(OrderIntent.status)).tuples().all())
        oldest = session.scalar(select(func.min(OrderIntent.created_at)).where(OrderIntent.status.in_(_WAITING)))
        outbox = dict(session.execute(select(EventOutbox.status, func.count()).group_by(EventOutbox.status)).tuples().all())
        # 재시도 대기 중인 이벤트도 만들어진 때부터 밀린 것으로 본다
        unsent = session.scalar(select(func.min(EventOutbox.created_at)).where(EventOutbox.status == "pending"))
        ACCOUNTS_BLOCKED.set(session.scalar(select(func.count()).select_from(Account).where(Account.blocked_reason.is_not(None))))
        KILL_SWITCH.set(session.get_one(KillSwitch, 1).engaged)
    now = datetime.now(timezone.utc)
    age = (now - oldest).total_seconds() if oldest else 0
    set_queue("outbox", outbox, max((now - unsent).total_seconds(), 0) if unsent else 0)
    set_queue("orders", {**dict.fromkeys(OPEN, 0), **counts}, max(age, 0))
