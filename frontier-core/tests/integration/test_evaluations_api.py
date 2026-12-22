"""판단 평가 통합 테스트 (실제 PostgreSQL 필요, analytics는 가짜): 기간이 지난 판단만 평가, 재실행 중복 없음, 합성 데이터 집계 제외."""

import httpx
from sqlalchemy import text

from frontier_core.clients.analytics import AnalyticsClient
from frontier_core.main import app


def test_evaluate_due_decisions(client, migrated_db):
    price = {"close": "100", "day": "2026-12-01"}

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"indicators": {"close": price["close"]}, "last_trade_date": price["day"],
                                         "data_source": "fixture-synthetic", "synthetic": True, "staleness_days": 1})

    app.state.analytics_client = AnalyticsClient("http://analytics", transport=httpx.MockTransport(handler))
    body = {"employee_id": "cio", "instrument_id": "XKRX:005930", "action": "WAIT", "rationale": "관망"}
    old = client.post("/api/v1/decisions", json=body).json()["id"]
    client.post("/api/v1/decisions", json=body)
    with migrated_db.begin() as conn:
        conn.execute(text("UPDATE decisions SET created_at = now() - interval '8 days' WHERE id = :id"), {"id": old})
    price.update(close="110", day="2026-12-08")
    assert client.post("/api/v1/evaluations/run").json() == {"evaluated": 1, "no_data": 0, "pending": 0}
    assert client.post("/api/v1/evaluations/run").json()["evaluated"] == 0
    rows = client.get("/api/v1/evaluations", params={"decision_id": old}).json()
    assert len(rows) == 1 and float(rows[0]["price_return"]) == 0.1 and rows[0]["hit"] is None
    assert client.get("/api/v1/evaluations/summary").json()["employees"] == []
    included = client.get("/api/v1/evaluations/summary", params={"include_synthetic": "true"}).json()
    assert included["employees"][0]["evaluated"] == 1
