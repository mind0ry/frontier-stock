"""업무 큐 순수 규칙 (DB 없이 테스트 가능): 재시도 대기 시간, 다음 일정 시각 계산, 안전 한도 상수.

안전 한도는 MASTER_PROMPT §4의 "무한 토론·재귀 업무 생성 제한"을 구현한다.
"""

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

# 하위 업무 최대 깊이 (CEO 업무=0 → 직원 제안 하위 업무 최대 3단계)
MAX_TASK_DEPTH = 3
# 직원별 대기(queued) 업무 상한 — 넘으면 새 업무 생성을 거부한다
MAX_QUEUED_PER_EMPLOYEE = 50
# 재시도 대기: 10초 × 2^(시도-1), 최대 10분
RETRY_BASE_SECONDS = 10
RETRY_MAX_SECONDS = 600

# 거래소 달력은 현지 날짜 기준이므로 일정의 시간대가 거래소와 같아야 한다
CALENDAR_TIMEZONE = {"XKRX": "Asia/Seoul", "XNYS": "America/New_York"}


def retry_delay(attempts: int) -> timedelta:
    seconds = min(RETRY_BASE_SECONDS * (2 ** max(attempts - 1, 0)), RETRY_MAX_SECONDS)
    return timedelta(seconds=seconds)


def next_run_at(weekdays: list[int], local_time: str, tz_name: str, after: datetime) -> datetime:
    """after 이후 처음 오는 (요일, 현지 시각)을 UTC로 반환. after는 timezone 포함 시각."""
    if not weekdays:
        raise ValueError("weekdays must not be empty")
    tz = ZoneInfo(tz_name)
    hour, minute = (int(x) for x in local_time.split(":"))
    local_after = after.astimezone(tz)
    for offset in range(0, 8):
        day = (local_after + timedelta(days=offset)).date()
        candidate = datetime(day.year, day.month, day.day, hour, minute, tzinfo=tz)
        if day.weekday() in weekdays and candidate > local_after:
            return candidate.astimezone(timezone.utc)
    raise AssertionError("unreachable: a weekday must match within 8 days")
