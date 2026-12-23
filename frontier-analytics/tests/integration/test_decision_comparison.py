"""AI 포함 재생 비교 준비 통합 테스트: 계좌·이벤트 준비의 멱등성, 상한, 규칙 신호와 출처 고정 조회 (실제 PostgreSQL 필요)."""

import uuid

from sqlalchemy import text

URL = "/api/v1/replay/decision-comparisons"
SAMSUNG, SOURCE = "XKRX:005930", "fixture-synthetic"


def _body(**extra) -> dict:
    return {"comparison_id": str(uuid.uuid4()), "currency": "KRW", "start": "2025-01-01", "end": "2025-12-30", "data_source": SOURCE,
            "initial_cash": "10000000", "instrument_ids": [SAMSUNG], "strategy": "momentum", "allow_synthetic": True, **extra}


def _ingest(client) -> None:
    client.post("/api/v1/ingestion/instruments", json={"provider": "fixture"})
    done = client.post("/api/v1/ingestion/daily-bars", json={"provider": "fixture", "instrument_ids": [SAMSUNG],
                                                             "start": "2024-06-01", "end": "2025-12-31"})
    assert done.status_code in (200, 201)


def test_prepare_is_idempotent_and_does_not_publish(client, migrated_db):
    _ingest(client)
    with migrated_db.begin() as conn:
        conn.execute(text("TRUNCATE outbox_messages"))
        conn.execute(text("DELETE FROM market_events"))
    body = _body()
    first = client.post(URL, json=body)
    assert first.status_code == 200, first.text
    result = first.json()
    assert client.post(URL, json=body).json() == result
    assert client.post(URL, json={**body, "initial_cash": "5"}).status_code == 409
    accounts = client.get("/api/v1/paper/accounts", params={"replay": "true"}).json()
    assert {a["id"] for a in accounts} == {v for v in result["accounts"].values() if v}
    assert {a["comparison_group"] for a in accounts} == {"quant", "ai", "quant_ai"}
    assert {a["replay_clock"] for a in accounts} == {accounts[0]["replay_clock"]}
    assert result["accounts"]["index"] is None and result["warnings"][0]["code"] == "missing_index_bars"
    times = [e["as_of"] for e in result["events"]]
    assert times == sorted(times) and times and len({e["event_id"] for e in result["events"]}) == len(times)
    assert all(e["replay_run_id"] == body["comparison_id"] and e["synthetic"] for e in result["events"])
    with migrated_db.begin() as conn:
        # 저장된 이벤트가 없어도 일봉에서 뽑고, 실제 업무로 이어지는 기록은 남기지 않는다
        assert conn.execute(text("SELECT (SELECT count(*) FROM outbox_messages) + (SELECT count(*) FROM market_events)")).scalar_one() == 0


def test_prepare_rejects_too_many_or_no_events(client):
    _ingest(client)
    many = client.post(URL, json=_body(max_events=1))
    assert many.status_code == 400 and "max_events" in many.text
    assert client.post(URL, json=_body(allow_synthetic=False)).status_code == 400
    assert client.get("/api/v1/paper/accounts", params={"replay": "true"}).json() == []


def test_signal_and_context_stay_inside_as_of_and_source(client, migrated_db):
    _ingest(client)
    accounts = client.post(URL, json=_body()).json()["accounts"]
    url = f"/api/v1/paper/accounts/{accounts['quant']}/signals/{SAMSUNG}"
    signal = client.get(url, params={"as_of": "2025-06-02T12:00:00Z"}).json()
    assert signal["as_of_trade_date"] <= "2025-06-02" and signal["signal"] in ("0", "1") and signal["instruments"] == 1
    assert client.get(f"/api/v1/paper/accounts/{accounts['quant']}/orders").json() == []
    assert client.get(url).status_code == 422
    assert client.get(url.replace(accounts["quant"], accounts["ai"]), params={"as_of": "2025-06-02T12:00:00Z"}).status_code == 400
    with migrated_db.begin() as conn:
        conn.execute(text("""
            INSERT INTO daily_bars (instrument_id, trade_date, open, high, low, close, volume, currency, adjusted, source, available_at,
                                    observed_at, revision)
            SELECT instrument_id, trade_date, open*10, high*10, low*10, close*10, volume, currency, adjusted, 'csv-test',
                   available_at, observed_at, 1 FROM daily_bars WHERE source = 'fixture-synthetic'"""))
    context = f"/api/v1/instruments/{SAMSUNG}/context"
    params = {"as_of": "2025-06-02T12:00:00Z"}
    pinned = client.get(context, params={**params, "data_source": "csv-test"}).json()
    default = client.get(context, params={**params, "include_synthetic": "true"}).json()
    assert pinned["data_source"] == "csv-test" and default["data_source"] == SOURCE
    assert float(pinned["indicators"]["close"]) == 10 * float(default["indicators"]["close"])
    assert client.get(context, params={**params, "data_source": SOURCE}).json()["data_source"] is None  # 합성은 허용해야 보인다


def test_index_account_buys_market_etf_when_bars_exist(client, migrated_db):
    _ingest(client)
    with migrated_db.begin() as conn:
        conn.execute(text("""
            INSERT INTO instruments SELECT (jsonb_populate_record(i, '{"instrument_id": "XKRX:069500", "symbol": "069500", "name": "KODEX 200",
                                                                      "asset_type": "etf", "external_ids": {}}')).*
            FROM instruments i WHERE instrument_id = 'XKRX:005930'"""))
        conn.execute(text("""
            INSERT INTO daily_bars (instrument_id, trade_date, open, high, low, close, volume, currency, adjusted, source, available_at,
                                    observed_at, revision)
            SELECT 'XKRX:069500', trade_date, open, high, low, close, volume, currency, adjusted, source, available_at, observed_at, 1
            FROM daily_bars WHERE instrument_id = 'XKRX:005930'"""))
    prepared = client.post(URL, json=_body()).json()
    assert prepared["warnings"] == []
    accounts = prepared["accounts"]
    for account_id in accounts.values():
        moved = client.post(f"/api/v1/paper/accounts/{account_id}/advance", json={"to": prepared["end_at"]})
        assert moved.status_code == 200, moved.text
    index = client.get(f"/api/v1/paper/accounts/{accounts['index']}").json()
    assert [p["instrument_id"] for p in index["positions"]] == ["XKRX:069500"] and index["comparison_group"] is None
    report = client.get("/api/v1/paper/comparison", params={"account_id": list(accounts.values()), "replay": "true",
                                                            "include_synthetic": "true"}).json()
    assert len(report["accounts"]) == 4 and report["market"]["instrument_id"] == "XKRX:069500" and report["excluded"] == []


def _disclosure(conn, title: str, available: str, category: str | None, case: str | None = None, synthetic: bool = True) -> str:
    item = str(uuid.uuid4())
    conn.execute(text(
        "INSERT INTO news_items (id, kind, source, external_id, title, url, publisher, category, case_id, published_at, date_only, "
        "available_at, observed_at, synthetic) VALUES (:id, 'disclosure', 'opendart', gen_random_uuid()::text, :t, 'https://example.invalid', '회사', :c, :case, "
        ":a, false, :a, now(), :s)"), {"id": item, "t": title, "a": available, "c": category, "case": case or item, "s": synthetic})
    conn.execute(text("INSERT INTO news_item_instruments VALUES (:id, 'XKRX:005930')"), {"id": item})
    return item


def test_disclosures_start_decisions_only_when_requested(client, migrated_db):
    _ingest(client)
    with migrated_db.begin() as conn:
        used = _disclosure(conn, "단일판매ㆍ공급계약체결", "2025-06-10T06:00:00Z", "contract")
        _disclosure(conn, "[기재정정]단일판매ㆍ공급계약체결", "2025-06-12T06:00:00Z", "contract", case=used)
        _disclosure(conn, "임원ㆍ주요주주특정증권등소유상황보고서", "2025-06-11T06:00:00Z", None)
        _disclosure(conn, "유상증자결정", "2024-06-11T06:00:00Z", "capital")  # 기간 밖
        _disclosure(conn, "유상증자결정", "2025-06-13T06:00:00Z", "capital", synthetic=False)  # 합성 시세와 섞지 않는다
        _disclosure(conn, "배당결정", "2024-12-31T16:00:00Z", "dividend")  # 구간 안이지만 첫 일봉보다 먼저 공개
    default = client.post(URL, json=_body()).json()
    assert {e["type"] for e in default["events"]} <= {"price_jump", "volume_spike"}
    body = _body(event_types=["disclosure"])
    result = client.post(URL, json=body).json()
    assert [(e["type"], e["payload"]["item_id"], e["data_source"]) for e in result["events"]] == [("disclosure", used, "opendart")]
    assert "disclosures_before_prices" in {w["code"] for w in result["warnings"]}
    assert client.post(URL, json=body).json() == result
