"""대기열 상태 지표: /metrics를 읽을 때 DB에서 업무 큐·memory outbox 건수와 가장 오래 밀린 시간을 조회한다."""

from datetime import datetime, timezone

from sqlalchemy import func, select

from frontier_core.academy.models import MemoryOutbox
from frontier_core.db import _session_factory
from frontier_core.observability import set_queue
from frontier_core.tasks.models import Task


async def collect() -> None:
    now = datetime.now(timezone.utc)
    async with _session_factory()() as session:
        for name, model, waiting, due in (
            ("tasks", Task, "queued", Task.run_after),
            ("memory_outbox", MemoryOutbox, "pending", MemoryOutbox.created_at),
        ):
            rows = await session.execute(select(model.status, func.count()).group_by(model.status))
            oldest = await session.scalar(select(func.min(due)).where(model.status == waiting, due <= now))
            set_queue(name, dict(rows.tuples().all()), (now - oldest).total_seconds() if oldest else 0.0)
