"""투자 판단 통합 테스트 (실제 PostgreSQL 필요, analytics는 가짜 클라이언트): 권한, 독립 리스크 검토, 모의 주문 실행·멱등 키, 상태 흐름."""

import json
import uuid

import httpx
from sqlalchemy import text

from frontier_core.clients.analytics import AnalyticsClient
from frontier_core.main import app

ACCOUNT = str(uuid.uuid4())
EVIDENCE = [{"type": "note", "value": "테스트 근거"}]


def _fake_analytics(orders: list, **result):
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/context"):
            return httpx.Response(200, json={"instrument_id": "XKRX:005930", "indicators": {"close": "70000"}})
        orders.append(request.headers.get("idempotency-key"))
        return httpx.Response(201, json={"id": "paper-1", "status": "filled", "filled_quantity": 1, "fill_price": "70035", **result})

    return AnalyticsClient("http://analytics", transport=httpx.MockTransport(handler))


def _propose(client, **extra):
    body = {"employee_id": "cio", "instrument_id": "XKRX:005930", "action": "BUY", "quantity": 1,
            "rationale": "테스트", "evidence": EVIDENCE, "paper_account_id": ACCOUNT, **extra}
    return client.post("/api/v1/decisions", json=body)


def test_full_flow(client):
    orders: list = []
    app.state.analytics_client = _fake_analytics(orders)
    decision = _propose(client).json()
    assert decision["status"] == "proposed" and decision["context_snapshot"]["status"] == "ok"
    # 승인 전 실행 불가
    assert client.post(f"/api/v1/decisions/{decision['id']}/execute").status_code == 409
    approved = client.post(
        f"/api/v1/decisions/{decision['id']}/review",
        json={"reviewer_id": "risk-manager", "approve": True, "note": "위험 범위 내"},
    ).json()
    assert approved["status"] == "approved"
    executed = client.post(f"/api/v1/decisions/{decision['id']}/execute").json()
    assert executed["status"] == "executed" and executed["execution"]["paper_order_id"] == "paper-1"
    assert orders == [f"decision:{decision['id']}"]


def test_partially_filled_order_counts_as_executed(client):
    app.state.analytics_client = _fake_analytics([], status="partially_filled", filled_quantity=3)
    path = f"/api/v1/decisions/{_propose(client, quantity=10).json()['id']}"
    client.post(f"{path}/review", json={"reviewer_id": "risk-manager", "approve": True, "note": "ok"})
    executed = client.post(f"{path}/execute").json()
    assert executed["status"] == "executed" and executed["execution"]["filled_quantity"] == 3


def test_pending_paper_order_is_tracked_until_filled(client):
    """다음 장 시가를 기다리는 주문은 worker가 같은 키로 확인한다. 조회 장애와 정책 변경은 실패로 기록하지 않는다."""
    import asyncio

    from frontier_core.db import _session_factory
    from frontier_core.decisions.service import refresh_pending

    state, sent = {"body": {"status": "pending", "filled_quantity": 0, "reference_price": "70000"}, "code": 201}, []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/context"):
            return httpx.Response(200, json={"instrument_id": "XKRX:005930", "indicators": {"close": "70000"}})
        sent.append((request.headers["idempotency-key"], json.loads(request.content)))
        return httpx.Response(state["code"], json={"id": "paper-1", **state["body"]})

    analytics = app.state.analytics_client = AnalyticsClient("http://analytics", transport=httpx.MockTransport(handler))

    def refresh():
        async def run():
            async with _session_factory()() as session:
                return await refresh_pending(session, analytics)
        return client.portal.call(run) if client.portal else asyncio.run(run())

    path = f"/api/v1/decisions/{_propose(client).json()['id']}"
    client.post(f"{path}/review", json={"reviewer_id": "risk-manager", "approve": True, "note": "ok"})
    first = client.post(f"{path}/execute").json()
    assert first["status"] == "submitted" and first["execution"]["order_delay_seconds"] >= 0
    assert sent[0][1]["fill_timing"] == "next_open"
    state["code"] = 503
    assert client.post(f"{path}/execute").status_code == 502 and refresh() == {}
    assert client.get(path).json()["status"] == "submitted"
    state["code"] = 200
    assert refresh() == {"submitted": 1}
    state["body"] = {"status": "filled", "filled_quantity": 1, "fill_price": "71000", "reference_price": "70000"}
    assert refresh() == {"executed": 1} and refresh() == {}
    done = client.get(path).json()
    assert done["execution"]["fill_price"] == "71000" and done["executed_at"] == first["executed_at"]
    assert done["execution"]["order_delay_seconds"] == first["execution"]["order_delay_seconds"]
    assert len(set(json.dumps(item) for item in sent)) == 1  # 항상 같은 키와 같은 요청


def test_replay_decision_uses_virtual_time(client, migrated_db):
    """재생 업무의 판단은 가상 시각의 자료로 만들고, 가상 시각 + AI 처리 시간으로 주문하고, 실시간 판단과 따로 집계된다."""
    seen: dict = {"context": [], "orders": []}
    prices = {"2025-03-03": "100", "2025-03-10": "110"}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/comparison"):
            seen["comparison"] = dict(request.url.params)
            return httpx.Response(200, json={"start": "2025-03-03", "end": "2025-03-31", "accounts": [{"account_id": ACCOUNT}]})
        if request.url.path.endswith("/context"):
            as_of = request.url.params.get("as_of")
            seen["context"].append(as_of)
            day = (as_of or "2026-12-23")[:10]
            return httpx.Response(200, json={"indicators": {"close": prices.get(day, "120")}, "last_trade_date": day,
                                             "data_source": "kis", "synthetic": False, "staleness_days": 0})
        seen["orders"].append(json.loads(request.content))
        return httpx.Response(201, json={"id": "paper-1", "status": "pending", "filled_quantity": 0})

    app.state.analytics_client = AnalyticsClient("http://analytics", transport=httpx.MockTransport(handler))
    task_id = client.post("/api/v1/tasks", json={"employee_id": "cio", "title": "재생", "instruction": "검토"}).json()["id"]
    with migrated_db.begin() as conn:
        conn.execute(text("UPDATE tasks SET run_mode='replay', as_of='2025-03-03T09:00:00Z', status='succeeded', tokens_used=700, "
                          "started_at='2026-12-23T01:00:00Z', finished_at='2026-12-23T01:00:40Z' WHERE id=:id"), {"id": task_id})
    assert _propose(client, task_id=str(uuid.uuid4())).status_code == 404
    refused = client.post("/api/v1/decisions", json={
        "employee_id": "cio", "instrument_id": "XKRX:005930", "action": "BUY", "quantity": 1, "rationale": "x", "evidence": EVIDENCE,
        "mode": "execution", "execution_account_id": ACCOUNT, "task_id": task_id})
    assert refused.status_code == 403
    decision = _propose(client, task_id=task_id).json()
    assert decision["as_of"].startswith("2025-03-03T09:00:00") and seen["context"][-1].startswith("2025-03-03T09:00:00")
    _propose(client, task_id=task_id)
    _propose(client)  # 실시간 판단: 구간 밖이라 사용량에 들어가지 않는다
    path = f"/api/v1/decisions/{decision['id']}"
    client.post(f"{path}/review", json={"reviewer_id": "risk-manager", "approve": True, "note": "ok"})
    assert client.post(f"{path}/execute").json()["status"] == "submitted"
    client.post(f"{path}/execute")
    assert seen["orders"][0]["as_of"] == "2025-03-03T09:00:40+00:00" and seen["orders"][0] == seen["orders"][1]
    # 7일·30일 평가가 가상 시각 기준으로 바로 끝난다
    assert client.post("/api/v1/evaluations/run").json()["evaluated"] == 4
    rows = client.get("/api/v1/evaluations", params={"decision_id": decision["id"]}).json()
    assert {float(r["price_return"]) for r in rows} == {0.1, 0.2}
    assert client.get("/api/v1/evaluations/summary").json()["employees"] == []
    assert client.get("/api/v1/evaluations/summary", params={"replay": "true"}).json()["employees"] == []  # 학습 종료일을 모르면 참고용
    reference = client.get("/api/v1/evaluations/summary", params={"replay": "true", "reference": "true"}).json()
    assert decision["knowledge"] == "unknown" and reference["employees"][0]["evaluated"] == 2
    body = client.get("/api/v1/market/paper-comparison", params={"replay": "true", "account_id": ACCOUNT}).json()
    assert body["accounts"][0]["ai_usage"] == {"decisions": 2, "reference_decisions": 2, "decisions_without_task": 0, "tasks": 1, "tokens": 700}
    assert seen["comparison"] == {"currency": "KRW", "replay": "true", "include_synthetic": "false", "account_id": ACCOUNT}


def test_permissions_and_independence(client):
    app.state.analytics_client = _fake_analytics([])
    assert _propose(client, employee_id="market-analyst").status_code == 403
    decision = _propose(client).json()
    url = f"/api/v1/decisions/{decision['id']}/review"
    assert client.post(url, json={"reviewer_id": "cio", "approve": True, "note": "x"}).status_code == 403
    assert client.post(url, json={"reviewer_id": "company-analyst", "approve": True, "note": "x"}).status_code == 403
    rejected = client.post(url, json={"reviewer_id": "risk-manager", "approve": False, "note": "근거 부족"}).json()
    assert rejected["status"] == "rejected"
    assert client.post(url, json={"reviewer_id": "risk-manager", "approve": True, "note": "x"}).status_code == 409


def test_wait_is_recorded_and_idempotent(client):
    app.state.analytics_client = _fake_analytics([])
    key = str(uuid.uuid4())
    body = {"employee_id": "cio", "instrument_id": "XKRX:005930", "action": "WAIT", "rationale": "관망"}
    first = client.post("/api/v1/decisions", json=body, headers={"Idempotency-Key": key})
    again = client.post("/api/v1/decisions", json=body, headers={"Idempotency-Key": key})
    assert first.json()["status"] == "recorded" and again.status_code == 200
    assert first.json()["id"] == again.json()["id"]
