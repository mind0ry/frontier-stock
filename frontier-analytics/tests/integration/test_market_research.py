"""전 종목 수집과 조건별 모의 매매 연구 통합 테스트: 이어받기, 거래정지·분할·상장폐지, 연구 작업과 조회 (실제 PostgreSQL 필요)."""

import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import httpx
import numpy as np
from sqlalchemy import text

from frontier_analytics.collectors.market import ingest_market_bars, published_at
from frontier_analytics.db import session_factory
from frontier_analytics.instruments.calendar import is_session
from frontier_analytics.jobs.handlers import JOB_KINDS
from frontier_analytics.config import get_settings
from frontier_analytics.providers.data_go_kr import SOURCE, DataGoKrProvider
from frontier_analytics.providers.http import RateLimiter

FIRST = date(2024, 1, 2)
NOW = datetime(2024, 1, 10, 6, tzinfo=timezone.utc)  # 한국 15시


def _item(day, code, name, close, vs=0, volume=1000, market="KOSPI", **extra):
    prices = dict.fromkeys(("mkp", "hipr", "lopr"), str(close) if volume else "0")
    return {"basDt": f"{day:%Y%m%d}", "srtnCd": code, "itmsNm": name, "mrktCtg": market, "clpr": str(close), "vs": str(vs),
            "trqu": str(volume), **prices, **extra}


def _provider(stocks, calls=None, etf=True):
    """stocks(날짜) -> 주식 행 목록. ETF는 하나를 늘 준다."""
    def handler(request):
        day = datetime.strptime(request.url.params["basDt"], "%Y%m%d").date()
        if calls is not None:
            calls.append(day)
        items = stocks(day)
        if "ETF" in request.url.path:
            items = [_item(day, "069500", "KODEX 200", 30000)] if items and etf else []
        return httpx.Response(200, json={"response": {"header": {"resultCode": "00"}, "body": {
            "totalCount": len(items), "items": {"item": items} if items else ""}}})
    return DataGoKrProvider("KEY%2B", httpx.MockTransport(handler), RateLimiter(0), lambda _: None)


def _market(day):
    if day == date(2024, 1, 9):
        return []  # 아직 나오지 않음
    rows = [_item(day, "005930", "삼성전자", 70000), _item(day, "900110", "코넥스", 10, market="KONEX")]
    if day <= date(2024, 1, 4):
        rows.append(_item(day, "000020", "사라질회사", 500, market="KOSDAQ"))
    # 거래정지 하루 뒤 10:1 액면분할로 재개
    rows.append({2: _item(day, "000040", "분할", 5000), 3: _item(day, "000040", "분할", 5000, volume=0)}.get(
        day.day, _item(day, "000040", "분할", 512, vs=10)))
    return rows


def test_market_ingest_resumes_and_handles_halts_splits_delistings(client, migrated_db):
    with session_factory()() as session:
        first = ingest_market_bars(session, _provider(_market), 2, NOW, FIRST)
        assert (first.status, first.params["days"], first.params["caught_up"]) == ("succeeded", 2, False)
        calls: list[date] = []
        second = ingest_market_bars(session, _provider(_market, calls), 100, NOW, FIRST)
        assert second.status == "succeeded" and second.params["caught_up"] and min(calls) == date(2024, 1, 4)
        assert second.params["end"] == "2024-01-08"
        failed = ingest_market_bars(session, _provider(lambda d: [_item(d, "005930", "삼성전자", 1)], etf=False), 9, NOW, FIRST)
        assert failed.status == "failed" and "only stock" in failed.error
    with migrated_db.connect() as conn:
        listed = dict(conn.execute(text("SELECT instrument_id, is_active FROM instruments")).tuples().all())
        assert listed == {"XKRX:005930": True, "XKRX:000040": True, "XKRX:069500": True, "XKOS:000020": False}
        days = conn.execute(text("SELECT trade_date, available_at FROM daily_bars WHERE instrument_id = 'XKRX:000040' ORDER BY 1")).all()
        assert [d.day for d, _ in days] == [2, 4, 5, 8]
        assert days[2][1] == published_at(date(2024, 1, 5)) == datetime(2024, 1, 8, 4, tzinfo=timezone.utc)
        assert conn.execute(text("SELECT instrument_id, ex_date, ratio FROM price_adjustments WHERE ratio < 0.5")).all() == [
            ("XKRX:000040", date(2024, 1, 4), Decimal("0.1"))]
        assert conn.scalar(text("SELECT count(*) FROM outbox_messages")) == 0


def test_rejected_key_is_reported_without_leaking_it(client):
    provider = DataGoKrProvider("SECRETKEY", httpx.MockTransport(lambda r: httpx.Response(403, json={
        "OpenAPI_ServiceResponse": {"cmmMsgHeader": {"returnReasonCode": "30"}}})), RateLimiter(0))
    with session_factory()() as session:
        run = ingest_market_bars(session, provider, 5, NOW, FIRST)
    assert run.status == "failed" and "code 30" in run.error and "SECRETKEY" not in run.error


def test_study_runs_on_stored_prices_once(client, migrated_db):
    rng = np.random.default_rng(5)
    days, day = [], date(2021, 1, 4)
    while len(days) < 620:
        if is_session("XKRX", day):
            days.append(day)
        day += timedelta(days=1)
    close = 10000 * np.exp(np.cumsum(rng.normal(0, 0.02, (len(days), 40)), axis=0))
    with migrated_db.begin() as conn:
        conn.execute(text("INSERT INTO instruments (instrument_id, exchange, symbol, name, currency, asset_type, is_active, external_ids, source) "
                          "SELECT 'XKRX:' || lpad((n * 10)::text, 6, '0'), 'XKRX', lpad((n * 10)::text, 6, '0'), '종목' || n, 'KRW', 'stock', true, "
                          "'{}', :s FROM generate_series(1, 40) n"), {"s": SOURCE})
        conn.execute(text("INSERT INTO daily_bars (instrument_id, trade_date, open, high, low, close, volume, currency, adjusted, source, available_at, "
                          "observed_at, revision) VALUES (:i, :d, :c, :h, :l, :c, 200000, 'KRW', false, :s, now(), now(), 1)"),
                     [{"i": f"XKRX:{(n + 1) * 10:06}", "d": d, "c": round(float(c), 2), "h": round(float(c) * 1.01, 2),
                       "l": round(float(c) * 0.99, 2), "s": SOURCE} for d, row in zip(days, close) for n, c in enumerate(row)])
        item = str(uuid.uuid4())
        conn.execute(text("INSERT INTO news_items (id, kind, source, external_id, title, url, publisher, category, case_id, published_at, date_only, "
                          "available_at, observed_at, synthetic) VALUES (:id, 'disclosure', 'opendart', 'x', '유상증자결정', 'u', 'p', 'capital', :id, "
                          ":a, true, :a, now(), false)"), {"id": item, "a": datetime(2022, 6, 1, 15, tzinfo=timezone.utc)})
        conn.execute(text("INSERT INTO news_item_instruments VALUES (:id, 'XKRX:000010')"), {"id": item})
        # 같은 결산기의 정정 보고서(나중에 공개)는 쓰지 않는다: 먼저 공개된 '영업이익 급증'만 신호가 된다
        conn.execute(text("INSERT INTO financial_reports (id, instrument_id, source, report_id, period_end, months, basis, currency, \"values\", prior, "
                          "available_at, observed_at) VALUES (gen_random_uuid(), 'XKRX:000020', 'opendart', :r, '2022-03-31', 3, 'consolidated', 'KRW', "
                          "cast(:v as jsonb), cast(:p as jsonb), :a, now())"),
                     [{"r": "1", "v": '{"operating_income": "150", "revenue": "1000"}', "p": '{"operating_income": "100", "revenue": "990"}',
                       "a": datetime(2022, 5, 16, 8, tzinfo=timezone.utc)},
                      {"r": "2", "v": '{"operating_income": "-5", "revenue": "1000"}', "p": '{"operating_income": "100", "revenue": "990"}',
                       "a": datetime(2022, 6, 20, 8, tzinfo=timezone.utc)}])
    kind, job = JOB_KINDS["pattern_study"], uuid.uuid4()
    with session_factory()() as session:
        outcome = kind.run(session, kind.schema(), get_settings(), job)
        assert kind.run(session, kind.schema(), get_settings(), job) == outcome
    assert outcome["id"] == str(job)
    result = client.get(f"/api/v1/pattern-studies/{job}").json()
    assert result["summary"]["instruments"] == 40 and result["summary"]["days"] == 620 and result["summary"]["simulated_trades"] > 1000
    signals = {r["signal"] for r in result["results"]}
    assert "disclosure:paid_capital_increase" in signals
    assert "financial:profit_up" in signals and "financial:turn_loss" not in signals
    assert "results" not in client.get("/api/v1/pattern-studies").json()[0]
    assert client.get(f"/api/v1/pattern-studies/{uuid.uuid4()}").status_code == 404
