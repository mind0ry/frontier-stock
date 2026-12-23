"""학습 루프 1단계: 성공한 업무 결과를 memory 기억 후보(episodic)로 만들고 outbox로 전달한다.

후보는 검증 전까지 검색 기본값(verified)에 나오지 않는다. 승격(verified)은 리스크 관리자 검토 등 별도 절차로만 한다(MASTER_PROMPT §9).
MockProvider 결과는 가짜이므로 mode="dev"로 등록해 실제 지식과 섞이지 않게 한다.
"""

import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from frontier_core.academy.models import MemoryOutbox
from frontier_core.academy.pattern_memory import SOURCE as PATTERN_SOURCE
from frontier_core.academy.review import review_task_for
from frontier_core.clients.memory import MemoryClient, MemoryClientError
from frontier_core.errors import Conflict
from frontier_core.tasks.models import Task
from frontier_core.tasks.service import create_task

logger = logging.getLogger(__name__)

MAX_CONTENT = 20000
MAX_ATTEMPTS = 20
SOURCE = "core.task"


def backoff(attempts: int) -> timedelta:
    return timedelta(seconds=min(5 * 2 ** max(attempts - 1, 0), 1800))


def task_result_candidate(task: Task, result: str, provider: str, finished_at: datetime) -> dict:
    """업무 결과 → memory 후보 요청 본문 (계약: memory MemoryCandidateCreate)."""
    content = f"[업무 결과] {task.title}\n지시: {task.instruction}\n결과: {result}"
    return {
        "namespace": f"employee:{task.employee_id}",
        "kind": "episodic",
        "content": content[:MAX_CONTENT],
        # mock 결과는 dev, replay 업무 결과는 replay, 그 외 general (모의·재현·실전 경험을 섞지 않는다)
        "mode": "dev" if provider == "mock" else ("replay" if task.run_mode == "replay" else "general"),
        "source": SOURCE,
        "source_ref": f"task:{task.id}",
        "observed_at": finished_at.isoformat(),
        "metadata": {
            "task_id": str(task.id),
            "task_kind": task.kind,
            "origin": task.origin,
            "origin_ref": task.origin_ref,
            "provider": provider,
            "run_mode": task.run_mode,
            "as_of": task.as_of.isoformat() if task.as_of else None,
        },
    }


def enqueue(session: AsyncSession, task: Task, payload: dict) -> None:
    """같은 트랜잭션에 outbox 행을 추가한다 (커밋은 호출자 책임)."""
    session.add(
        MemoryOutbox(
            task_id=task.id,
            payload=payload,
            idempotency_key=f"task-result:{task.id}",
            status="pending",
            attempts=0,
        )
    )


async def publish_batch(
    session: AsyncSession, client: MemoryClient, batch_size: int = 20, create_reviews: bool = True
) -> dict[str, int]:
    """대기 후보를 memory에 등록한다. 4xx는 영구 실패, 연결 오류·5xx는 지수 대기 후 재시도.
    create_reviews=True면 dev가 아닌 후보마다 리스크 관리자 검증 업무를 같은 트랜잭션에 만든다."""
    now = datetime.now(timezone.utc)
    rows = (
        await session.scalars(
            select(MemoryOutbox)
            .where(MemoryOutbox.status == "pending", MemoryOutbox.next_attempt_at <= now)
            .order_by(MemoryOutbox.id)
            .limit(batch_size)
            .with_for_update(skip_locked=True)
        )
    ).all()
    counts = {"sent": 0, "retry": 0, "failed": 0}
    for row in rows:
        row.attempts += 1
        try:
            created = await client.propose(idempotency_key=row.idempotency_key, **row.payload)
            row.status, row.sent_at, row.memory_id, row.last_error = "sent", now, created.get("id"), None
            counts["sent"] += 1
            if (create_reviews and row.payload.get("mode") != "dev" and row.memory_id
                    and row.payload.get("source") != PATTERN_SOURCE):
                try:
                    await create_task(
                        session, review_task_for(row.memory_id, row.payload), origin="employee",
                        origin_ref=f"memory:{row.memory_id}", commit=False,
                    )
                except Conflict as exc:
                    # 대기 상한 초과 등: 검증 업무는 나중에 CEO가 직접 처리할 수 있다.
                    logger.warning("review task not created for %s: %s", row.memory_id, exc)
        except MemoryClientError as exc:
            permanent = exc.status_code is not None and 400 <= exc.status_code < 500
            if permanent or row.attempts >= MAX_ATTEMPTS:
                row.status = "failed"
                counts["failed"] += 1
                logger.error("memory outbox %s failed: %s", row.id, exc)
            else:
                row.next_attempt_at = now + backoff(row.attempts)
                counts["retry"] += 1
            row.last_error = str(exc)[:500]
    await session.commit()
    return counts
