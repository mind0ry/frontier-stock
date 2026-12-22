"""장기 작업 큐 로직: 등록(멱등·대기 상한), 조회·취소, SKIP LOCKED 임대, 임대 연장, 완료·재시도·실패.

임대가 만료된 작업은 다른 worker가 이어받고, 최대 시도를 넘으면 failed로 끝낸다. 결과 저장은 lease_token이 같을 때만 한다.
"""

import hashlib
import json
import uuid
from collections.abc import Sequence
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from frontier_analytics.errors import Conflict, NotFound
from frontier_analytics.jobs.handlers import JOB_KINDS
from frontier_analytics.jobs.models import AnalyticsJob

MAX_QUEUED = 100
BACKOFF_BASE_SECONDS = 10
BACKOFF_MAX_SECONDS = 600


def backoff(attempts: int) -> timedelta:
    return timedelta(seconds=min(BACKOFF_BASE_SECONDS * 2 ** max(attempts - 1, 0), BACKOFF_MAX_SECONDS))


def request_hash(kind: str, params: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps([kind, params], sort_keys=True).encode()).hexdigest()


def _existing(session: Session, key: str, fingerprint: str) -> AnalyticsJob | None:
    job = session.scalar(select(AnalyticsJob).where(AnalyticsJob.idempotency_key == key))
    if job is not None and job.request_hash != fingerprint:
        raise Conflict("Idempotency-Key was used with a different request")
    return job


def queue_is_full(session: Session) -> bool:
    queued = session.scalar(select(func.count()).select_from(AnalyticsJob).where(AnalyticsJob.status == "queued"))
    return queued >= MAX_QUEUED


def add_job(
    session: Session, kind: str, params: dict[str, Any], idempotency_key: str | None = None, trace_id: str | None = None
) -> AnalyticsJob:
    """검증된 params로 작업 행을 추가한다 (커밋은 호출자 책임)."""
    job = AnalyticsJob(
        id=uuid.uuid4(), kind=kind, params=params, status="queued", idempotency_key=idempotency_key,
        request_hash=request_hash(kind, params), attempts=0, max_attempts=JOB_KINDS[kind].max_attempts, trace_id=trace_id,
    )
    session.add(job)
    return job


def enqueue(
    session: Session, kind: str, params: dict[str, Any], idempotency_key: str | None = None, trace_id: str | None = None
) -> tuple[AnalyticsJob, bool]:
    """params를 종류별 스키마로 검증해 등록한다(형식 오류는 pydantic ValidationError). 반환: (작업, 새로 등록 여부)."""
    params = JOB_KINDS[kind].schema.model_validate(params).model_dump(mode="json")
    fingerprint = request_hash(kind, params)
    if idempotency_key and (job := _existing(session, idempotency_key, fingerprint)):
        return job, False
    if queue_is_full(session):
        raise Conflict(f"too many queued jobs (max {MAX_QUEUED})")
    job = add_job(session, kind, params, idempotency_key, trace_id)
    try:
        session.commit()
    except IntegrityError:
        # 같은 키의 동시 요청: 먼저 저장된 작업을 돌려준다.
        session.rollback()
        if idempotency_key and (job := _existing(session, idempotency_key, fingerprint)):
            return job, False
        raise
    session.refresh(job)
    return job, True


def get_job(session: Session, job_id: uuid.UUID) -> AnalyticsJob:
    job = session.get(AnalyticsJob, job_id)
    if job is None:
        raise NotFound(f"job {job_id} not found")
    return job


def list_jobs(session: Session, status: str | None, kind: str | None, limit: int) -> Sequence[AnalyticsJob]:
    query = select(AnalyticsJob).order_by(AnalyticsJob.created_at.desc()).limit(limit)
    if status:
        query = query.where(AnalyticsJob.status == status)
    if kind:
        query = query.where(AnalyticsJob.kind == kind)
    return session.scalars(query).all()


def cancel(session: Session, job_id: uuid.UUID) -> AnalyticsJob:
    """대기 중인 작업만 취소한다 (실행 중인 계산은 중간에 멈출 수 없다)."""
    job = session.get(AnalyticsJob, job_id, with_for_update=True)
    if job is None:
        raise NotFound(f"job {job_id} not found")
    if job.status != "queued":
        raise Conflict(f"only queued jobs can be cancelled (job is {job.status})")
    job.status, job.finished_at = "cancelled", datetime.now(timezone.utc)
    session.commit()
    return job


# ---------- worker 쪽 ----------


def claim(session: Session, lease_seconds: int) -> AnalyticsJob | None:
    """실행할 작업 하나를 임대한다. 임대가 만료된 작업도 시도 횟수가 남았으면 이어받는다."""
    expired = and_(AnalyticsJob.status == "running", AnalyticsJob.lease_expires_at <= func.clock_timestamp())
    session.execute(
        update(AnalyticsJob)
        .where(expired, AnalyticsJob.attempts >= AnalyticsJob.max_attempts)
        .values(status="failed", error="lease expired after max attempts", lease_token=None, lease_expires_at=None,
                finished_at=func.now())
        .execution_options(synchronize_session=False)
    )
    job = session.scalar(
        select(AnalyticsJob)
        .where(AnalyticsJob.attempts < AnalyticsJob.max_attempts,
               or_(and_(AnalyticsJob.status == "queued", AnalyticsJob.run_after <= func.clock_timestamp()), expired))
        .order_by(AnalyticsJob.created_at)
        .limit(1)
        .with_for_update(skip_locked=True)
    )
    if job is not None:
        job.status, job.lease_token = "running", uuid.uuid4()
        job.attempts += 1
        job.lease_expires_at = func.clock_timestamp() + timedelta(seconds=lease_seconds)
        job.started_at = func.now()
    session.commit()
    if job is not None:
        session.refresh(job)
    return job


def extend_lease(session: Session, job_id: uuid.UUID, token: uuid.UUID, lease_seconds: int) -> bool:
    updated = session.scalar(
        update(AnalyticsJob)
        .where(AnalyticsJob.id == job_id, AnalyticsJob.lease_token == token, AnalyticsJob.status == "running",
               AnalyticsJob.lease_expires_at > func.clock_timestamp())
        .values(lease_expires_at=func.clock_timestamp() + timedelta(seconds=lease_seconds))
        .returning(AnalyticsJob.id)
        .execution_options(synchronize_session=False)
    )
    session.commit()
    return updated is not None


def finish(
    session: Session, job_id: uuid.UUID, token: uuid.UUID, *, result: dict[str, Any] | None = None,
    error: str | None = None, retryable: bool = False,
) -> str | None:
    """결과를 저장한다. 반환: 최종 상태(queued면 재시도 대기), 임대를 이미 잃었으면 None."""
    job = session.scalar(
        select(AnalyticsJob)
        .where(AnalyticsJob.id == job_id, AnalyticsJob.lease_token == token, AnalyticsJob.status == "running")
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if job is None or job.lease_expires_at is None or job.lease_expires_at <= session.scalar(select(func.clock_timestamp())):
        session.rollback()
        return None
    now = datetime.now(timezone.utc)
    job.lease_token = job.lease_expires_at = None
    job.error = error[:2000] if error else None
    if error is None:
        job.status, job.result, job.finished_at = "succeeded", result, now
    elif retryable and job.attempts < job.max_attempts:
        job.status, job.run_after = "queued", now + backoff(job.attempts)
    else:
        job.status, job.finished_at = "failed", now
    status = job.status
    session.commit()
    return status
