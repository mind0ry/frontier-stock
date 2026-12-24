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


def test_market_check_finds_wrong_prices_not_just_late_ones(client, migrated_db):
    days = [date(2026, 12, d) for d in (1, 2, 3, 4, 7, 8, 9, 10, 11, 14, 15, 16)]
    with migrated_db.begin() as conn:
        conn.execute(text("INSERT INTO instruments (instrument_id, exchange, symbol, name, currency, asset_type, is_active, external_ids, source) "
                          "SELECT 'XKRX:' || lpad((n * 10)::text, 6, '0'), 'XKRX', lpad((n * 10)::text, 6, '0'), 's' || n, 'KRW', 'stock', true, "
                          "'{}'::jsonb, :s FROM generate_series(1, 100) n"), {"s": SOURCE})
        conn.execute(text("INSERT INTO daily_bars (instrument_id, trade_date, open, high, low, close, volume, currency, adjusted, source, "
                          "available_at, observed_at, revision) SELECT instrument_id, d, 1000, 1010, 990, 1000, 1, 'KRW', false, :s, now(), now(), 1 "
                          "FROM instruments, unnest(cast(:days as date[])) d"), {"s": SOURCE, "days": days})
    assert client.get("/api/v1/data-quality").json()["issues"] == []
    with migrated_db.begin() as conn:
        # 12-15: 10종목이 빠졌다. 12-16: 1번은 5:1 분할(조정 있음)이라 정상, 2번은 조정 없이 반 토막, 3번은 종가가 고가보다 높다
        conn.execute(text("DELETE FROM daily_bars WHERE trade_date = '2026-12-15' AND instrument_id > 'XKRX:000900'"))
        conn.execute(text("UPDATE daily_bars SET open = 200, high = 202, low = 198, close = 200 WHERE trade_date = '2026-12-16' AND instrument_id = 'XKRX:000010'"))
        conn.execute(text("INSERT INTO price_adjustments (instrument_id, source, ex_date, ratio, uncertainty) VALUES ('XKRX:000010', :s, '2026-12-16', 0.2, 0)"),
                     {"s": SOURCE})
        conn.execute(text("UPDATE daily_bars SET open = 500, high = 505, low = 495, close = 500 WHERE trade_date = '2026-12-16' AND instrument_id = 'XKRX:000020'"))
        conn.execute(text("UPDATE daily_bars SET close = 1050 WHERE trade_date = '2026-12-16' AND instrument_id = 'XKRX:000030'"))
        # 4번은 며칠 쉬었다가 크게 움직였다: 세지 않는다
        conn.execute(text("DELETE FROM daily_bars WHERE trade_date IN ('2026-12-14', '2026-12-15') AND instrument_id = 'XKRX:000040'"))
        conn.execute(text("UPDATE daily_bars SET open = 2000, high = 2020, low = 1980, close = 2000 WHERE trade_date = '2026-12-16' AND instrument_id = 'XKRX:000040'"))
    result = client.get("/api/v1/data-quality").json()
    found = {(i["code"], i["trade_date"]): i for i in result["issues"]}
    assert set(found) == {("count_drop", "2026-12-15"), ("big_moves", "2026-12-16"), ("bad_prices", "2026-12-16")}
    assert found["count_drop", "2026-12-15"]["count"] == 89 and found["big_moves", "2026-12-16"]["examples"] == ["XKRX:000020"]
    assert found["bad_prices", "2026-12-16"]["examples"] == ["XKRX:000030"] and result["last_trade_date"] == "2026-12-16"
    assert client.get("/api/v1/data-quality", params={"source": "없는 출처"}).json()["days_checked"] == 0
