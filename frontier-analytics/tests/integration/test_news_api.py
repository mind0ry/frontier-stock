"""뉴스·공시 통합 테스트 (실제 PostgreSQL 필요): 수집 작업, 사건 묶음, 관심 종목 이벤트, 재수집 중복 없음, 합성 자료 기본 제외."""

from frontier_analytics.config import get_settings
from frontier_analytics.db import _session_factory
from frontier_analytics.job_worker import run_once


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
