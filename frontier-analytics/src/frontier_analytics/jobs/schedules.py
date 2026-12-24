"""정기 작업 일정: 지정 요일·현지 시각이 되면 작업 큐에 등록한다. 기본 비활성이며 같은 회차는 한 번만 등록한다.

거래소 달력을 지정한 일정은 휴장일을 건너뛴다. worker가 매 반복 확인한다.
멈춰 있던 동안 놓친 회차는 몰아서 실행하지 않고 가장 이른 1회만 등록한다.
repeat_minutes와 until_time을 주면 그날 local_time부터 until_time까지 그 간격으로 반복한다(장중 공시 수집 등).
"""

from collections.abc import Sequence
from datetime import datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import Boolean, DateTime, Integer, String, func, select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, Session, mapped_column

from frontier_analytics.instruments.calendar import is_session
from frontier_analytics.jobs.handlers import JOB_KINDS
from frontier_analytics.jobs.service import add_job, queue_is_full
from frontier_analytics.storage.base import Base


class JobSchedule(Base):
    __tablename__ = "job_schedules"

    id: Mapped[str] = mapped_column(String(50), primary_key=True)
    kind: Mapped[str] = mapped_column(String(30))
    params: Mapped[dict[str, Any]] = mapped_column(JSONB)
    # 0=월 ... 6=일
    weekdays: Mapped[list[int]] = mapped_column(JSONB)
    local_time: Mapped[str] = mapped_column(String(5))  # "HH:MM"
    timezone: Mapped[str] = mapped_column(String(50))
    # XKRX | XNYS. 있으면 현지 날짜가 거래일일 때만 실행한다
    calendar: Mapped[str | None] = mapped_column(String(10))
    # 둘 다 있으면 local_time부터 until_time까지 repeat_minutes마다 실행한다
    repeat_minutes: Mapped[int | None] = mapped_column(Integer)
    until_time: Mapped[str | None] = mapped_column(String(5))
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    next_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


def next_run_at(
    weekdays: Sequence[int], local_time: str, tz_name: str, after: datetime, calendar: str | None = None,
    repeat_minutes: int | None = None, until_time: str | None = None,
) -> datetime:
    """after 이후 처음 오는 (요일, 현지 시각)을 UTC로 돌려준다. calendar가 있으면 거래일만 고른다.

    repeat_minutes와 until_time이 있으면 하루 안에서 local_time부터 until_time까지의 반복 시각도 후보가 된다.
    """
    tz = ZoneInfo(tz_name)
    hour, minute = (int(x) for x in local_time.split(":"))
    local = after.astimezone(tz)
    last = hour * 60 + minute
    if repeat_minutes and until_time:
        last = max(last, int(until_time[:2]) * 60 + int(until_time[3:]))
    # 요일 하나만 고른 일정이 연휴와 겹쳐도 찾을 수 있게 달력이 있으면 더 멀리 본다
    for offset in range(60 if calendar else 8):
        day = local.date() + timedelta(days=offset)
        if day.weekday() not in weekdays or (calendar is not None and not is_session(calendar, day)):
            continue
        for slot in range(hour * 60 + minute, last + 1, repeat_minutes or 24 * 60):
            candidate = datetime(day.year, day.month, day.day, slot // 60, slot % 60, tzinfo=tz)
            if candidate > local:
                return candidate.astimezone(timezone.utc)
    raise ValueError("no matching day: check weekdays and calendar")


def upsert_schedule(
    session: Session, schedule_id: str, kind: str, params: dict[str, Any], weekdays: list[int], local_time: str,
    tz_name: str, enabled: bool, now: datetime | None = None, calendar: str | None = None,
    repeat_minutes: int | None = None, until_time: str | None = None,
) -> tuple[JobSchedule, bool]:
    """params는 작업 종류 스키마로 검증한다(형식 오류는 pydantic ValidationError). 반환: (일정, 새로 생성 여부)."""
    params = JOB_KINDS[kind].schema.model_validate(params).model_dump(mode="json")
    schedule = session.get(JobSchedule, schedule_id, with_for_update=True)
    created = schedule is None
    if created:
        schedule = JobSchedule(id=schedule_id)
        session.add(schedule)
    schedule.kind, schedule.params, schedule.enabled = kind, params, enabled
    schedule.weekdays, schedule.local_time, schedule.timezone = sorted(set(weekdays)), local_time, tz_name
    schedule.calendar, schedule.repeat_minutes, schedule.until_time = calendar, repeat_minutes, until_time
    schedule.next_run_at = (
        next_run_at(schedule.weekdays, local_time, tz_name, now or datetime.now(timezone.utc), calendar, repeat_minutes, until_time)
        if enabled else None
    )
    session.commit()
    session.refresh(schedule)
    return schedule, created


def list_schedules(session: Session) -> Sequence[JobSchedule]:
    return session.scalars(select(JobSchedule).order_by(JobSchedule.id)).all()


def enqueue_due(session: Session, now: datetime | None = None) -> int:
    """시각이 된 일정마다 작업을 등록한다. 반환: 등록한 작업 수. 작업 등록과 다음 회차 갱신은 같은 트랜잭션이다."""
    now = now or datetime.now(timezone.utc)
    due = session.scalars(
        select(JobSchedule)
        .where(JobSchedule.enabled.is_(True), JobSchedule.next_run_at <= now)
        .order_by(JobSchedule.next_run_at)
        .with_for_update(skip_locked=True)
    ).all()
    count = 0
    for schedule in due:
        if queue_is_full(session):
            # 다음 회차로 넘기지 않고 대기열이 빌 때까지 기다린다.
            break
        add_job(session, schedule.kind, schedule.params, f"schedule:{schedule.id}:{schedule.next_run_at.isoformat()}")
        schedule.last_run_at = schedule.next_run_at
        schedule.next_run_at = next_run_at(
            schedule.weekdays, schedule.local_time, schedule.timezone, now, schedule.calendar, schedule.repeat_minutes,
            schedule.until_time)
        count += 1
    session.commit()
    return count
