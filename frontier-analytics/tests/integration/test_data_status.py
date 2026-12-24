"""시세 신선도 통합 테스트: 출처별 마지막 날짜, 들어와 있어야 할 날짜, 빠진 거래일 수 (실제 PostgreSQL 필요)."""

from datetime import date, datetime, timezone

from sqlalchemy import text

from frontier_analytics.collectors.market import published_at
from frontier_analytics.data_quality.freshness import data_status, expected_day, missing_sessions
from frontier_analytics.db import session_factory
from frontier_analytics.providers.data_go_kr import SOURCE


def test_expected_day_follows_publication_time():
    # 2026-12-23(수) 일봉은 12-24(목) 13시(UTC 04시)에 나온다
    assert expected_day(SOURCE, "KRW", datetime(2026, 12, 24, 3, tzinfo=timezone.utc)) == date(2026, 12, 22)
    assert expected_day(SOURCE, "KRW", datetime(2026, 12, 24, 5, tzinfo=timezone.utc)) == date(2026, 12, 23)
    # 다른 출처는 장 마감(15:30)부터
    assert expected_day("kis", "KRW", datetime(2026, 12, 24, 7, tzinfo=timezone.utc)) == date(2026, 12, 24)
    # 주말과 휴일(12-25)은 세지 않는다
    assert missing_sessions("KRW", date(2026, 12, 23), date(2026, 12, 28)) == 2
    assert missing_sessions("KRW", date(2026, 12, 23), date(2026, 12, 23)) == 0


def test_status_lists_sources_and_strategy_account_source_without_bars(client, migrated_db):
    now = datetime(2026, 12, 24, 5, tzinfo=timezone.utc)
    with migrated_db.begin() as conn:
        conn.execute(text("INSERT INTO instruments (instrument_id, exchange, symbol, name, currency, asset_type, is_active, external_ids, source) "
                          "VALUES ('XKRX:005930', 'XKRX', '005930', '삼성전자', 'KRW', 'stock', true, '{}', :s)"), {"s": SOURCE})
        conn.execute(text("INSERT INTO daily_bars (instrument_id, trade_date, open, high, low, close, volume, currency, adjusted, source, "
                          "available_at, observed_at, revision) VALUES ('XKRX:005930', :d, 1, 1, 1, 1, 1, 'KRW', false, :s, :a, now(), 1)"),
                     [{"d": d, "s": SOURCE, "a": published_at(d)} for d in (date(2026, 12, 18), date(2026, 12, 21))])
    client.post("/api/v1/paper/accounts", json={"name": "미국", "currency": "USD", "initial_cash": "1000", "strategy": "momentum",
                                                "instrument_ids": ["XNAS:AAPL"], "data_source": "kis"})
    with session_factory()() as session:
        rows = {(r["source"], r["currency"]): r for r in data_status(session, now, ())}
    korea = rows[SOURCE, "KRW"]
    assert (korea["last_trade_date"], korea["expected_trade_date"], korea["missing_sessions"], korea["instruments"]) == (
        date(2026, 12, 21), date(2026, 12, 23), 2, 1)
    assert rows["kis", "USD"]["last_trade_date"] is None and rows["kis", "USD"]["missing_sessions"] > 0
    assert client.get("/api/v1/data-status").status_code == 200
