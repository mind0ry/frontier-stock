"""거래소 달력: 특정 날짜가 거래일인지, 수집한 일봉에 빠진 거래일이 있는지 확인한다 (exchange_calendars).

임시 휴장처럼 라이브러리에 아직 없는 휴일이 있을 수 있다. 달력 범위를 벗어난 날짜는 평일을 거래일로 본다.
pandas를 함께 불러오므로 실제로 달력이 필요할 때만 import한다.
"""

from collections.abc import Collection
from datetime import date, datetime, time, timedelta, timezone
from functools import lru_cache
from zoneinfo import ZoneInfo

from frontier_analytics.instruments.schemas import EXCHANGE_CURRENCY

# 지원 달력과 현지 시간대. 코스닥은 XKRX, 나스닥·NYSE American·Arca는 XNYS와 휴장일이 같다고 본다.
CALENDAR_TIMEZONE = {"XKRX": "Asia/Seoul", "XNYS": "America/New_York"}
_CURRENCY_CALENDAR = {"KRW": "XKRX", "USD": "XNYS"}
# 장 마감 후 이 시간이 지나야 일봉이 나왔어야 한다고 본다 (공급자 게시 지연 고려)
PUBLISH_MARGIN = timedelta(hours=24)


# 통화별 정규장 시작 시각. 개장이 늦춰지는 날(수능일 등)은 구분하지 않는다
_OPEN = {"KRW": (time(9, 0), ZoneInfo("Asia/Seoul")), "USD": (time(9, 30), ZoneInfo("America/New_York"))}


def next_open_day(currency: str, when: datetime) -> date:
    """when 이후 처음 시작할 수 있는 장의 현지 날짜 (휴장일인지는 확인하지 않는다)."""
    opens, tz = _OPEN[currency]
    local = when.astimezone(tz)
    return local.date() if local.time() < opens else local.date() + timedelta(days=1)


@lru_cache(maxsize=4)
def _load(name: str, year: int):
    """달력은 만든 날부터 1년 뒤까지만 다룬다. 오래 실행되는 worker를 위해 해가 바뀌면 새로 만든다."""
    import exchange_calendars

    return exchange_calendars.get_calendar(name, start="2000-01-01")


def _calendar(name: str):
    return _load(name, datetime.now(timezone.utc).year)


def calendar_for(exchange: str) -> str:
    return _CURRENCY_CALENDAR[EXCHANGE_CURRENCY[exchange]]


def is_session(name: str, day: date) -> bool:
    if day.weekday() >= 5:
        return False
    calendar = _calendar(name)
    if not calendar.first_session.date() <= day <= calendar.last_session.date():
        return True
    return bool(calendar.is_session(day.isoformat()))


def session_close(exchange: str, day: date) -> datetime | None:
    """달력으로 마감 시각을 확인할 수 있는 거래일에만 UTC 시각을 반환한다."""
    calendar = _calendar(calendar_for(exchange))
    label = day.isoformat()
    if calendar.first_session.date() <= day <= calendar.last_session.date() and calendar.is_session(label):
        return calendar.session_close(label).to_pydatetime()
    return None


def missing_sessions(exchange: str, start: date, end: date, received: Collection[date], now: datetime) -> list[date]:
    """start~end의 거래일 중 일봉이 나왔어야 하는데 received에 없는 날짜."""
    calendar = _calendar(calendar_for(exchange))
    start, end = max(start, calendar.first_session.date()), min(end, calendar.last_session.date(), now.date())
    if start > end:
        return []
    return [
        session.date()
        for session in calendar.sessions_in_range(start.isoformat(), end.isoformat())
        if session.date() not in received and calendar.session_close(session) + PUBLISH_MARGIN <= now
    ]
