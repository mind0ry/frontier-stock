"""대기열·수집 상태 지표: /metrics를 읽을 때 DB에서 작업 큐·outbox 건수, 가장 오래 밀린 시간, 마지막 수집 성공 시각을 조회한다."""

from datetime import datetime, timezone

from sqlalchemy import func, select

from frontier_analytics.collectors.models import IngestionRun
from frontier_analytics.db import _session_factory
from frontier_analytics.events.models import OutboxMessage
from frontier_analytics.jobs.models import AnalyticsJob
from frontier_analytics.observability import LAST_SUCCESS, set_queue


def collect() -> None:
    now = datetime.now(timezone.utc)
    with _session_factory()() as session:
        for name, model, waiting, due in (
            ("jobs", AnalyticsJob, "queued", AnalyticsJob.run_after),
            ("event_outbox", OutboxMessage, "pending", OutboxMessage.created_at),
        ):
            counts = dict(session.execute(select(model.status, func.count()).group_by(model.status)).tuples().all())
            oldest = session.scalar(select(func.min(due)).where(model.status == waiting, due <= now))
            set_queue(name, counts, (now - oldest).total_seconds() if oldest else 0.0)
        rows = session.execute(
            select(IngestionRun.provider, IngestionRun.dataset, func.max(IngestionRun.finished_at))
            .where(IngestionRun.status.in_(["succeeded", "partial"]), IngestionRun.finished_at.is_not(None))
            .group_by(IngestionRun.provider, IngestionRun.dataset)
        ).all()
        for provider, dataset, finished_at in rows:
            LAST_SUCCESS.labels(provider, dataset).set(finished_at.timestamp())
