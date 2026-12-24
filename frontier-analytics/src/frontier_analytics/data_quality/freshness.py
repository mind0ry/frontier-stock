"""시세가 제때 들어오고 있는지: 출처·통화별 마지막 일봉 날짜와, 지금쯤 들어와 있어야 할 날짜, 그 사이 빠진 거래일 수.

수집이 실패하면 작업 실패로 알 수 있지만 일정이 아예 돌지 않으면(컴퓨터가 꺼짐 등) 아무 기록도 남지 않는다. 그 경우를 찾기 위한 것이다.
- 금융위원회 자료(data_go_kr)는 다음 거래일 13시에 나온다. 그 밖의 출처는 장 마감 시각부터 있어야 한다고 본다.
- 정기 수집이 돌기 전 몇 시간은 1일이 빠진 것으로 보일 수 있다. 알림은 2일부터 하도록 사용하는 쪽에서 정한다.
"""

from datetime import date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from frontier_analytics.collectors.market import published_at
from frontier_analytics.instruments.calendar import is_session, session_close
from frontier_analytics.paper_trading.models import PaperAccount
from frontier_analytics.providers.data_go_kr import SOURCE as MARKET_SOURCE
from frontier_analytics.storage.market_data import DEFAULT_PRICE_SOURCE, DailyBarRecord

# 통화 → (거래일 달력, 현지 시간대)
MARKETS = {"KRW": ("XKRX", ZoneInfo("Asia/Seoul")), "USD": ("XNYS", ZoneInfo("America/New_York"))}
# 최근 이 기간에 일봉이 있는 출처만 본다 (오래전에 쓰다 만 출처는 뺀다)
RECENT = timedelta(days=45)
LOOK_BACK = 15


def _known_at(source: str, calendar: str, zone: ZoneInfo, day: date) -> datetime:
    """day의 일봉을 알 수 있게 되는 시각."""
    if source == MARKET_SOURCE:
        return published_at(day)
    return session_close(calendar, day) or datetime.combine(day + timedelta(days=1), time.min, zone)


def expected_day(source: str, currency: str, now: datetime) -> date | None:
    """지금쯤 일봉이 들어와 있어야 하는 가장 최근 거래일."""
    calendar, zone = MARKETS[currency]
    day = now.astimezone(zone).date()
    for _ in range(LOOK_BACK):
        if is_session(calendar, day) and _known_at(source, calendar, zone, day) <= now:
            return day
        day -= timedelta(days=1)
    return None


def missing_sessions(currency: str, last: date | None, expected: date | None) -> int:
    """last 다음 날부터 expected까지의 거래일 수. 일봉이 한 번도 없었으면 최근 LOOK_BACK일 안의 거래일 수."""
    if expected is None:
        return 0
    calendar = MARKETS[currency][0]
    day, count = last or expected - timedelta(days=LOOK_BACK), 0
    while day < expected:
        day += timedelta(days=1)
        count += is_session(calendar, day)
    return count


def data_status(session: Session, now: datetime, synthetic_sources: tuple[str, ...]) -> list[dict[str, Any]]:
    table = DailyBarRecord
    recent = dict(((source, currency), day) for source, currency, day in session.execute(
        select(table.source, table.currency, func.max(table.trade_date))
        .where(table.trade_date >= now.date() - RECENT, table.adjusted.is_(False), DEFAULT_PRICE_SOURCE)
        .group_by(table.source, table.currency)))
    # 전략 계좌가 쓰는 출처는 최근 일봉이 없어도 빠뜨리지 않는다
    for source, currency in session.execute(select(PaperAccount.data_source, PaperAccount.currency).where(
            PaperAccount.strategy.is_not(None), PaperAccount.data_source.is_not(None), PaperAccount.replay_clock.is_(None)).distinct()):
        if (source, currency) not in recent and currency in MARKETS:
            recent[source, currency] = session.scalar(select(func.max(table.trade_date)).where(
                table.source == source, table.currency == currency, table.adjusted.is_(False)))
    result = []
    for (source, currency), last in sorted(recent.items()):
        if currency not in MARKETS:
            continue
        expected = expected_day(source, currency, now)
        count = session.scalar(select(func.count()).where(
            table.trade_date == last, table.source == source, table.currency == currency, table.adjusted.is_(False))) if last else 0
        result.append({"source": source, "currency": currency, "synthetic": source in synthetic_sources, "last_trade_date": last,
                       "instruments": count, "expected_trade_date": expected,
                       "missing_sessions": missing_sessions(currency, last, expected)})
    return result
