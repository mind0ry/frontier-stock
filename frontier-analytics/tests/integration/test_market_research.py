"""전 종목 수집과 조건별 모의 매매 연구 통합 테스트: 이어받기, 거래정지·분할·상장폐지, 연구 작업과 조회 (실제 PostgreSQL 필요)."""

import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import httpx
import numpy as np
import pytest
from sqlalchemy import text

from frontier_analytics.collectors.market import ingest_listed_shares, ingest_market_bars, published_at
from frontier_analytics.db import session_factory
from frontier_analytics.errors import DomainError
from frontier_analytics.instruments.calendar import is_session
from frontier_analytics.jobs.handlers import JOB_KINDS
from frontier_analytics.config import get_settings
from frontier_analytics.pattern_research import valuation
from frontier_analytics.pattern_research.engine import Panel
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
    assert result["summary"]["buy"] + result["summary"]["avoid"] <= result["summary"]["counts"]["confirmed"]
    assert any(set(r["by_year"]) >= {"2022"} for r in result["results"]) and 0.003 < result["summary"]["round_trip_cost"] < 0.006
    signals = {r["signal"] for r in result["results"]}
    assert result["labels"]["disclosure:paid_capital_increase"] == "유상증자 공시가 나온 종목" and set(result["labels"]) == signals
    assert "disclosure:paid_capital_increase" in signals
    assert "financial:profit_up" in signals and "financial:turn_loss" not in signals
    assert "results" not in client.get("/api/v1/pattern-studies").json()[0]
    assert client.get(f"/api/v1/pattern-studies/{uuid.uuid4()}").status_code == 404


def test_listed_shares_keep_changes_and_backfill_resumes(client, migrated_db):
    def market(day):
        # 2월 중순에 5:1 분할로 주식 수가 늘어난다
        shares = 500 if day >= date(2024, 2, 15) else 100
        return [_item(day, "005930", "삼성전자", 70000, lstgStCnt=str(shares)), _item(day, "000660", "SK하이닉스", 100000, lstgStCnt="300")]

    def stored():
        with migrated_db.connect() as conn:
            return [tuple(r) for r in conn.execute(text(
                "SELECT instrument_id, trade_date, shares FROM listed_shares ORDER BY 1, 2")).all()]
    now = datetime(2024, 4, 5, 6, tzinfo=timezone.utc)
    with session_factory()() as session:
        # 일봉과 함께 받으면 바뀐 날만 저장한다
        ingest_market_bars(session, _provider(market), 200, now, FIRST)
        assert stored() == [("XKRX:000660", FIRST, 300), ("XKRX:005930", FIRST, 100), ("XKRX:005930", date(2024, 2, 15), 500)]
        # 이미 일봉만 받아 둔 DB: 달마다 하루씩 채우고, 멈춘 곳부터 잇는다
        session.execute(text("DELETE FROM listed_shares"))
        session.commit()
        calls: list[date] = []
        first = ingest_listed_shares(session, _provider(market, calls), 2, now)
        assert (first.status, first.params["end"], first.params["caught_up"]) == ("succeeded", "2024-02-01", False)
        second = ingest_listed_shares(session, _provider(market, calls), 100, now)
        assert second.params["caught_up"] and sorted(set(calls)) == [FIRST, date(2024, 2, 1), date(2024, 3, 4), date(2024, 4, 1)]
        assert stored() == [("XKRX:000660", FIRST, 300), ("XKRX:005930", FIRST, 100), ("XKRX:005930", date(2024, 3, 4), 500)]
        available = session.execute(text("SELECT max(available_at) FROM listed_shares")).scalar()
        assert available == published_at(date(2024, 3, 4))


def test_valuation_uses_only_what_was_known_and_survives_splits(client, migrated_db, monkeypatch):
    days = [d for n in range(420) if is_session("XKRX", d := date(2023, 1, 2) + timedelta(days=n))]
    stocks, split = 30, 200
    ids = [f"XKRX:{(n + 1) * 10:06}" for n in range(stocks)]
    # n번째 종목의 시가총액은 (n+1)억 원. 0번은 split일에 10:1로 나뉜다
    close = np.tile(np.full(stocks, 1000.0), (len(days), 1))
    close[:split, 0] = 10000 / 10  # 마지막 날 기준으로 분할을 반영한 종가라 값이 그대로다
    with migrated_db.begin() as conn:
        conn.execute(text("INSERT INTO instruments (instrument_id, exchange, symbol, name, currency, asset_type, is_active, external_ids, source) "
                          "VALUES (:i, 'XKRX', :c, :i, 'KRW', 'stock', true, '{}', :s)"), [{"i": i, "c": i[5:], "s": SOURCE} for i in ids])
        conn.execute(text("INSERT INTO listed_shares VALUES (:i, :s, :d, :n, :a)"),
                     [{"i": i, "s": SOURCE, "d": days[0], "n": 100_000 * (n + 1) // (10 if n == 0 else 1), "a": published_at(days[0])}
                      for n, i in enumerate(ids)])
        conn.execute(text("INSERT INTO price_adjustments (instrument_id, source, ex_date, ratio, uncertainty) VALUES (:i, :s, :d, 0.1, 0)"),
                     {"i": ids[0], "s": SOURCE, "d": days[split]})
        # 모두 순자산 10억·순이익 1억. 1번은 적자. 결산 4개월 뒤 공개
        conn.execute(text("INSERT INTO financial_reports (id, instrument_id, source, report_id, period_end, months, basis, currency, \"values\", prior, "
                          "available_at, observed_at) VALUES (gen_random_uuid(), :i, 'opendart', 'a', '2022-12-31', 12, 'consolidated', 'KRW', "
                          "cast(:v as jsonb), '{}', :a, now())"),
                     [{"i": i, "v": '{"equity": "1000000000", "net_income": "%d"}' % (-1 if n == 1 else 100_000_000),
                       "a": datetime(2023, 4, 30, 23, tzinfo=timezone.utc)} for n, i in enumerate(ids)])
    monkeypatch.setattr(valuation, "MIN_COVERAGE", 20)
    panel, everyone = Panel(*[close] * 4, np.ones(close.shape)), np.ones(close.shape, bool)
    with session_factory()() as session:
        cap = valuation.market_caps(session, SOURCE, days, ids, close, None)
        # 분할 전에 본 주식 수라도 분할 뒤 시가총액이 1/10로 줄지 않는다
        assert np.allclose(cap[0], cap[-1]) and np.allclose(cap[-1], 1e8 * np.arange(1, stocks + 1))
        signals = valuation.valuation_signals(session, SOURCE, days, ids, panel, everyone, (), False)
        opened = days.index(date(2023, 5, 2))  # 4-30은 일요일, 5-1은 휴장
        cheap = signals["valuation:book_cheap"]
        assert not cheap[:opened].any() and set(np.flatnonzero(cheap[opened])) == {0, 1, 2}
        assert set(np.flatnonzero(signals["valuation:earnings_cheap"][opened])) == {0, 2, 3}  # 적자인 1번은 뺀다
        assert set(np.flatnonzero(signals["valuation:loss"][opened])) == {1}
        assert set(np.flatnonzero(signals["valuation:big_cap"][-1])) == {27, 28, 29}
        # 결산일에서 400일이 지난 보고서는 쓰지 않는다
        stale = next(n for n, d in enumerate(days) if d >= date(2022, 12, 31) + valuation.STALE_REPORT)
        assert cheap[stale - 1].any() and not cheap[stale:].any()
        # as_of 전에 공개되지 않은 것은 보이지 않는다
        early = valuation.valuation_signals(session, SOURCE, days, ids, panel, everyone, (), False, datetime(2023, 4, 1, tzinfo=timezone.utc))
        assert "valuation:book_cheap" not in early
        monkeypatch.setattr(valuation, "MIN_COVERAGE", 200)
        assert valuation.valuation_signals(session, SOURCE, days, ids, panel, everyone, (), False) == {}


def test_pick_backtest_job_compares_variants_on_stored_prices(client, migrated_db):
    with migrated_db.begin() as conn:
        conn.execute(text("INSERT INTO instruments (instrument_id, exchange, symbol, name, currency, asset_type, is_active, external_ids, source) "
                          "SELECT 'XKRX:' || lpad((n * 10)::text, 6, '0'), 'XKRX', lpad((n * 10)::text, 6, '0'), 's' || n, 'KRW', "
                          "'stock', true, '{}'::jsonb, :s FROM generate_series(1, 30) n "
                          "UNION ALL SELECT 'XKRX:069500', 'XKRX', '069500', 'KODEX 200', 'KRW', 'etf', true, '{}'::jsonb, :s"), {"s": SOURCE})
        # 종목마다 오르는 속도가 다르다. 평일만 있는 가짜 달력 440일
        conn.execute(text("INSERT INTO daily_bars (instrument_id, trade_date, open, high, low, close, volume, currency, adjusted, source, available_at, "
                          "observed_at, revision) SELECT i.instrument_id, d, p, p * 1.01, p * 0.99, p, 200000, 'KRW', false, :s, d + 1, now(), 1 "
                          "FROM instruments i, LATERAL (SELECT d::date AS d, round((10000 * power(1 + 0.0002 * (ascii(right(i.symbol, 2)) % 7), "
                          "row_number() OVER (ORDER BY d)))::numeric, 2) AS p FROM generate_series('2023-01-02'::date, '2024-09-06', '1 day') d "
                          "WHERE extract(isodow FROM d) < 6) q"), {"s": SOURCE})
    kind = JOB_KINDS["pick_backtest"]
    variants = [{"name": "기준", "avoid": [], "size": 5}, {"name": "쉬기", "avoid": [], "size": 5, "cash_in_downtrend": True},
                {"name": "싼 종목 먼저", "size": 5, "prefer": ["valuation:book_cheap"]}]
    with session_factory()() as session:
        result = kind.run(session, kind.schema(variants=variants), get_settings(), uuid.uuid4())
    base, rest, cheap = result["variants"]
    assert result["market"]["instrument_id"] == "XKRX:069500" and result["instruments"] == 30
    assert base["all"]["return"] > 0 and base["periods"] >= 6 and base["discovery"]["end"] == base["holdout"]["start"]
    assert set(base["by_year"]) <= {"2023", "2024"} and rest["resting"] == 0  # 꾸준히 오르는 시장이라 쉬지 않는다
    # 재무 자료가 없어 먼저 담을 조건을 만들 수 없는 조합은 계산하지 않고 표시한다
    assert cheap["all"] is None and cheap["missing"] == ["valuation:book_cheap"]
    assert client.post("/api/v1/jobs", json={"kind": "pick_backtest", "params": {"variants": [{"size": 1}]}}).status_code == 202
    with session_factory()() as session, pytest.raises(DomainError):
        kind.run(session, kind.schema(variants=[{"size": 1}]), get_settings(), uuid.uuid4())
