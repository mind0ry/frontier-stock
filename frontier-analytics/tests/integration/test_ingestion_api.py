"""analytics API 통합 테스트 (실제 PostgreSQL 필요): 종목 수집·조회, 일봉 수집·재수집 멱등성, as_of 시점 필터, 합성 데이터 기본 제외, 부분 실패 기록."""

PERIOD = {"start": "2026-11-02", "end": "2026-11-13"}


def _seed(client):
    run = client.post("/api/v1/ingestion/instruments", json={"provider": "fixture"}).json()
    assert run["status"] == "succeeded" and run["rows_stored"] == 5


def _ingest(client, ids, **period):
    body = {"provider": "fixture", "instrument_ids": ids, **(period or PERIOD)}
    return client.post("/api/v1/ingestion/daily-bars", json=body).json()


def test_instruments_seed_and_search(client):
    _seed(client)
    assert client.get("/api/v1/instruments/XKRX:005930").json()["name"] == "삼성전자"
    assert [i["instrument_id"] for i in client.get("/api/v1/instruments?exchange=XNAS").json()] == [
        "XNAS:AAPL",
        "XNAS:NVDA",
    ]
    assert client.get("/api/v1/instruments?q=하이닉스").json()[0]["instrument_id"] == "XKRX:000660"
    assert client.get("/api/v1/instruments/XKRX:999999").status_code == 404


def test_upsert_instrument(client):
    body = {"exchange": "XNAS", "symbol": "msft", "name": "Microsoft", "source": "manual"}
    assert client.put("/api/v1/instruments/XNAS:MSFT", json=body).status_code == 201
    assert client.put("/api/v1/instruments/XNAS:MSFT", json=body).status_code == 200
    assert client.put("/api/v1/instruments/XNAS:AAPL", json=body).status_code == 400


def test_daily_bar_ingestion_and_idempotency(client):
    _seed(client)
    run = _ingest(client, ["XKRX:005930"])
    assert run["status"] == "succeeded" and run["rows_stored"] == 10
    again = _ingest(client, ["XKRX:005930"])
    assert again["status"] == "succeeded"
    bars = client.get("/api/v1/instruments/XKRX:005930/bars/daily?include_synthetic=true").json()["bars"]
    assert len(bars) == 10
    # 같은 값 재수집은 revision을 올리지 않는다.
    assert {b["revision"] for b in bars} == {1}
    assert isinstance(bars[0]["close"], str)
    assert client.get(f"/api/v1/ingestion/runs/{run['id']}").json()["rows_stored"] == 10


def test_synthetic_excluded_by_default_and_as_of(client):
    _seed(client)
    _ingest(client, ["XNAS:AAPL"])
    url = "/api/v1/instruments/XNAS:AAPL/bars/daily"
    assert client.get(url).json()["bars"] == []
    # 2026-11-05 장 마감(16:00 ET) + 30분 이후 시점 → 11-02~11-05 4개만 알 수 있다.
    as_of = "2026-11-05T22:00:00Z"
    bars = client.get(url, params={"include_synthetic": "true", "as_of": as_of}).json()["bars"]
    assert [b["trade_date"] for b in bars] == ["2026-11-02", "2026-11-03", "2026-11-04", "2026-11-05"]
    assert client.get(url, params={"include_synthetic": "true", "as_of": "2026-11-05T22:00:00"}).status_code == 400


def test_partial_failure_recorded(client):
    _seed(client)
    run = _ingest(client, ["XKRX:005930", "XKRX:999999"])
    assert run["status"] == "partial"
    assert any(i["code"] == "unknown_instrument" for i in run["issues"])
    assert client.post(
        "/api/v1/ingestion/daily-bars", json={"provider": "nope", "instrument_ids": ["XKRX:005930"], **PERIOD}
    ).status_code == 404
