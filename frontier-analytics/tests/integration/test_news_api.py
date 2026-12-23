"""뉴스·공시 통합 테스트: 수집·사건 묶음·이벤트와 공시 전략의 백테스트·재생 모의 계좌를 검증한다."""

from datetime import datetime, timedelta, timezone

import httpx
from sqlalchemy import update

from frontier_analytics.config import get_settings
from frontier_analytics.db import _session_factory
from frontier_analytics.job_worker import run_once
from frontier_analytics.providers.http import RateLimiter
from frontier_analytics.providers.opendart import OpenDartProvider
from frontier_analytics.storage.market_data import DailyBarRecord

SAMSUNG = "XKRX:005930"
SK_HYNIX = "XKRX:000660"


def _mock_dart(monkeypatch, filings, *, fail_next_page=False):
    def handler(request):
        params = request.url.params
        assert params["bgn_de"] == params["end_de"]
        day = params["bgn_de"]
        if params["corp_cls"] == "K" or day not in filings or params["page_no"] == "2":
            return httpx.Response(200, json={"status": "013"})
        row = {"corp_name": "삼성전자", "report_nm": filings[day], "stock_code": "005930",
               "rcept_no": f"{day}000001", "rcept_dt": day}
        return httpx.Response(200, json={"status": "000", "total_page": 2 if fail_next_page else 1, "list": [row]})

    provider = OpenDartProvider("test-key", httpx.MockTransport(handler), RateLimiter(0), sleep=lambda _: None)
    monkeypatch.setattr("frontier_analytics.jobs.handlers.get_provider", lambda *_: provider)


def _backfill_job(client, start, end):
    response = client.post("/api/v1/jobs", json={"kind": "ingest_news", "params": {
        "provider": "opendart", "start": str(start), "end": str(end), "instrument_ids": [SAMSUNG],
    }})
    assert response.status_code == 202, response.text
    assert run_once(_session_factory(), get_settings()) is True
    return client.get(f"/api/v1/jobs/{response.json()['id']}").json()


def _ingest(client, **params):
    assert client.post("/api/v1/jobs", json={"kind": "ingest_news", "params": {"provider": "fixture", "lookback_days": 5, **params}}
                       ).status_code == 202
    assert run_once(_session_factory(), get_settings()) is True
    job = client.get("/api/v1/jobs").json()[0]
    assert job["status"] == "succeeded", job
    return client.get(f"/api/v1/ingestion/runs/{job['result']['id']}").json()


def test_ingest_cluster_events_and_dedupe(client):
    client.post("/api/v1/ingestion/instruments", json={"provider": "fixture"})
    first = _ingest(client, instrument_ids=["XKRX:005930"])
    assert first["rows_stored"] == first["rows_received"] > 0 and first["events_detected"] > 0
    assert _ingest(client, instrument_ids=["XKRX:005930"])["rows_stored"] == 0

    assert client.get("/api/v1/news").json() == []
    news = client.get("/api/v1/news", params={"include_synthetic": "true", "kind": "news", "instrument_id": "XKRX:005930"}).json()
    by_url = {n["url"].rsplit("/", 2)[1:][0] + n["url"][-10:]: n["case_id"] for n in news}
    day = news[0]["url"][-10:]
    assert by_url["n1" + day] == by_url["n2" + day]
    events = client.get("/api/v1/events", params={"type": "news"}).json()
    # 같은 사건의 두 기사 중 하나만 이벤트가 된다
    assert len({e["payload"]["item_id"] for e in events}) == len(events) <= len(news) / 2
    early = client.get("/api/v1/news", params={"include_synthetic": "true", "as_of": "2020-01-01T00:00:00Z"}).json()
    assert early == []


def test_without_watch_list_nothing_is_published(client):
    client.post("/api/v1/ingestion/instruments", json={"provider": "fixture"})
    assert _ingest(client)["events_detected"] == 0


def test_storage_only_news_collection_keeps_records_without_events(client):
    client.post("/api/v1/ingestion/instruments", json={"provider": "fixture"})
    result = _ingest(client, instrument_ids=[SAMSUNG], publish_events=False)
    assert result["rows_stored"] > 0 and result["events_detected"] == 0
    assert result["params"]["publish_events"] is False
    assert client.get("/api/v1/events", params={"include_synthetic": "true"}).json() == []


def test_disclosure_backfill_replay_and_backtests_agree(client, monkeypatch):
    client.post("/api/v1/ingestion/instruments", json={"provider": "fixture"})
    response = client.post("/api/v1/ingestion/daily-bars", json={"provider": "fixture",
        "instrument_ids": [SAMSUNG, SK_HYNIX], "start": "2025-02-01", "end": "2025-03-25",
    })
    assert response.status_code == 200 and response.json()["status"] == "succeeded", response.text
    # 외부 시세가 저장된 경로를 검증한다. 가격은 격리 테스트에서 생성한 값이다.
    with _session_factory()() as session:
        session.execute(update(DailyBarRecord).values(source="test-price"))
        session.commit()

    body = {"instrument_id": SAMSUNG, "strategy": "capital_raise_pause", "params": {"pause_days": 2},
            "start": "2025-02-04", "end": "2025-02-07", "data_source": "test-price", "initial_cash": "10000000"}
    response = client.post("/api/v1/backtests", json=body)
    assert response.status_code == 201, response.text
    assert response.json()["metrics"]["warnings"] == [{"code": "missing_disclosure_coverage", "instrument_id": SAMSUNG,
                                                        "first_trade_date": "2025-02-04", "uncovered_signals": 4}]
    _mock_dart(monkeypatch, {"20250203": "유상증자결정", "20250205": "[기재정정]유상증자결정", "20250206": "무상증자결정"})
    for start, end in (("2025-02-02", "2025-02-05"), ("2025-02-06", "2025-03-25")):
        job = _backfill_job(client, start, end)
        assert job["status"] == "succeeded", job
        run = client.get(f"/api/v1/ingestion/runs/{job['result']['id']}").json()
        assert run["rows_stored"] > 0 and run["events_detected"] == 0 and run["status"] == "succeeded"
    repeated = _backfill_job(client, "2025-02-02", "2025-02-05")
    assert client.get(f"/api/v1/ingestion/runs/{repeated['result']['id']}").json()["rows_stored"] == 0

    news = client.get("/api/v1/news", params={"instrument_id": SAMSUNG, "kind": "disclosure"}).json()
    assert [(item["category"], item["category_detail"]) for item in news] == [
        ("capital", "bonus_issue"), ("capital", "paid_capital_increase"), ("capital", "paid_capital_increase"),
    ]
    assert news[1]["case_id"] == news[2]["case_id"] and news[0]["case_id"] != news[2]["case_id"]
    page = client.get("/api/v1/news", params={"instrument_id": SAMSUNG, "kind": "disclosure", "limit": 1, "offset": 1})
    assert page.json() == news[1:2]
    assert client.get("/api/v1/news", params={"as_of": "2025-02-03T10:00:00Z"}).json() == []
    assert client.get("/api/v1/events", params={"type": "disclosure"}).json() == []
    run = client.post("/api/v1/backtests", json=body).json()
    assert "warnings" not in run["metrics"]
    assert [(t["date"], t["side"]) for t in run["trades"]] == [("2025-02-07", "buy")]
    early_run = client.post("/api/v1/backtests", json={**body, "start": "2025-02-03"}).json()
    assert early_run["trades"][0]["date"] == "2025-02-04"

    portfolio = client.post("/api/v1/backtests/portfolio", json={**body, "instrument_ids": [SAMSUNG, SK_HYNIX],
                                                                "rebalance_every": 1}).json()
    assert next(t["date"] for t in portfolio["trades"] if t["instrument_id"] == SAMSUNG) == "2025-02-07"
    assert next(t["date"] for t in portfolio["trades"] if t["instrument_id"] == SK_HYNIX) == "2025-02-05"
    walk_forward = client.post("/api/v1/backtests/walk-forward", json={**body, "end": "2025-03-25",
        "param_grid": {"pause_days": [1, 2]}, "train_bars": 20, "test_bars": 5,
    }).json()
    assert walk_forward["kind"] == "walk_forward" and walk_forward["metrics"]["trials"] == 2
    assert "warnings" not in walk_forward["metrics"]

    account = client.post("/api/v1/paper/accounts", json={"name": "disclosure-paper", "currency": "KRW",
        "strategy": body["strategy"], "strategy_params": body["params"], "instrument_ids": [SAMSUNG],
        "initial_cash": body["initial_cash"], "data_source": body["data_source"], "replay_start": "2025-02-03T12:00:00Z",
    })
    assert account.status_code == 201, account.text
    path = f"/api/v1/paper/accounts/{account.json()['id']}"
    assert client.post(f"{path}/advance", json={"to": "2025-02-05T12:00:00Z"}).status_code == 200
    assert client.get(f"{path}/orders").json() == []
    assert client.post(f"{path}/advance", json={"to": "2025-02-07T12:00:00Z"}).status_code == 200
    orders = client.get(f"{path}/orders").json()
    assert [(order["price_date"], order["side"], order["status"]) for order in orders if order["status"] == "filled"] == [
        (run["trades"][0]["date"], "buy", "filled"),
    ]


def test_backfill_does_not_publish_recent_filings_or_mark_incomplete_fetch_as_covered(client, monkeypatch):
    from frontier_analytics.strategy_engine.base import DISCLOSURE_TZ

    client.post("/api/v1/ingestion/instruments", json={"provider": "fixture"})
    yesterday = datetime.now(timezone.utc).astimezone(DISCLOSURE_TZ).date() - timedelta(days=1)
    filings = {f"{yesterday:%Y%m%d}": "유상증자결정"}
    _mock_dart(monkeypatch, filings, fail_next_page=True)
    job = _backfill_job(client, yesterday, yesterday)
    assert job["status"] == "queued" and job["attempts"] == 1
    assert client.get("/api/v1/news").json() == []
    with _session_factory()() as session:
        from sqlalchemy import select

        from frontier_analytics.collectors.models import IngestionRun

        run = session.scalar(select(IngestionRun).where(IngestionRun.dataset == "news"))
        assert run.status == "failed" and "disclosure_coverage" not in run.params

    _mock_dart(monkeypatch, filings)
    job = _backfill_job(client, yesterday, yesterday)
    assert job["status"] == "succeeded", job
    assert len(client.get("/api/v1/news").json()) == 1
    assert client.get("/api/v1/events", params={"type": "disclosure"}).json() == []
