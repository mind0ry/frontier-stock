"""거래소 달력 단위 테스트: 한국·미국 휴장일, 달력 범위 밖 처리, 일정의 휴장일 건너뛰기와 입력 검증, 누락 거래일 계산."""

from datetime import date, datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from frontier_analytics.api.schemas import JobSchedulePut
from frontier_analytics.instruments.calendar import is_session, missing_sessions
from frontier_analytics.jobs.schedules import next_run_at
from frontier_analytics.main import app

WEEKDAYS = [0, 1, 2, 3, 4]


@pytest.mark.parametrize(("name", "day", "expected"), [
    ("XKRX", date(2026, 12, 24), True),
    ("XKRX", date(2026, 12, 25), False),  # 성탄절
    ("XKRX", date(2026, 12, 31), False),  # 연말 휴장 (미국은 개장)
    ("XNYS", date(2026, 12, 31), True),
    ("XNYS", date(2026, 11, 26), False),  # 추수감사절 (한국은 개장)
    ("XKRX", date(2026, 11, 26), True),
    ("XKRX", date(2026, 12, 26), False),  # 토요일
    ("XKRX", date(2099, 1, 1), True),  # 달력 범위 밖의 평일은 막지 않는다
])
def test_is_session(name, day, expected):
    assert is_session(name, day) is expected


def test_schedule_skips_holidays_only_with_calendar():
    after = datetime(2026, 12, 24, 10, 0, tzinfo=timezone.utc)  # 목요일 19:00 KST
    assert next_run_at(WEEKDAYS, "18:30", "Asia/Seoul", after) == datetime(2026, 12, 25, 9, 30, tzinfo=timezone.utc)
    assert next_run_at(WEEKDAYS, "18:30", "Asia/Seoul", after, "XKRX") == datetime(2026, 12, 28, 9, 30, tzinfo=timezone.utc)
    # 12월 25일·1월 1일이 모두 금요일이라 금요일 일정은 8일 안에 거래일이 없다
    assert next_run_at([4], "18:30", "Asia/Seoul", after, "XKRX") == datetime(2027, 1, 8, 9, 30, tzinfo=timezone.utc)
    # 미국은 현지 날짜로 판단한다
    assert next_run_at(WEEKDAYS, "18:00", "America/New_York", after, "XNYS") == datetime(2026, 12, 24, 23, 0, tzinfo=timezone.utc)


def test_schedule_calendar_validation():
    ok = {"kind": "daily_pipeline", "params": {}, "local_time": "18:30", "calendar": "XKRX"}
    assert JobSchedulePut(**ok).calendar == "XKRX"
    for bad in ({"calendar": "XNYS"}, {"calendar": "XLON"}, {"weekdays": [5, 6]}):
        with pytest.raises(ValidationError):
            JobSchedulePut(**{**ok, **bad})


def test_missing_sessions():
    start, end = date(2026, 12, 23), date(2026, 12, 31)
    received = {date(2026, 12, 23), date(2026, 12, 28)}
    later = datetime(2027, 1, 5, tzinfo=timezone.utc)
    expected = [date(2026, 12, 24), date(2026, 12, 29), date(2026, 12, 30)]
    assert missing_sessions("XKRX", start, end, received, later) == expected
    assert missing_sessions("XKOS", start, end, received, later) == expected  # 코스닥도 같은 달력
    # 마감 후 24시간이 지나지 않은 날은 아직 게시 전일 수 있다 (12월 24일 마감 06:30 UTC)
    close = datetime(2026, 12, 24, 6, 30, tzinfo=timezone.utc)
    assert missing_sessions("XKRX", start, end, received, close + timedelta(hours=23)) == []
    assert missing_sessions("XKRX", start, end, received, close + timedelta(hours=24)) == expected[:1]
    assert missing_sessions("XKRX", end, start, set(), later) == []
    assert missing_sessions("XKRX", date(2098, 1, 1), date(2099, 1, 1), set(), later) == []


def test_calendar_api():
    client = TestClient(app)
    url = "/api/v1/market-calendar"
    assert client.get(f"{url}/XKRX/2026-12-25").json() == {"calendar": "XKRX", "date": "2026-12-25", "is_session": False}
    assert client.get(f"{url}/XNYS/2026-12-31").json()["is_session"] is True
    assert client.get(f"{url}/XLON/2026-12-25").status_code == 422
