"""회의·정책 통합 테스트 (실제 PostgreSQL 필요): 회의 라운드·발언 수·CIO 요약·예산 중단, 정책 초안·CEO 활성화·버전 교체, 판단 실행 한도 차단."""

import uuid

import httpx

from frontier_core.clients.analytics import AnalyticsClient
from frontier_core.main import app


def test_meeting_rounds_and_summary(client):
    body = {"topic": "반도체 비중 확대 여부", "participants": ["market-analyst", "risk-manager"], "max_rounds": 2}
    meeting = client.post("/api/v1/meetings", json=body).json()
    assert meeting["status"] == "completed" and meeting["summary"].startswith("[모의 응답]")
    rounds = [m["round"] for m in meeting["messages"]]
    assert rounds == [1, 1, 2, 2, 0] and meeting["messages"][-1]["employee_id"] == "cio"
    assert client.get(f"/api/v1/meetings/{meeting['id']}").json()["tokens_used"] == meeting["tokens_used"]
    stopped = client.post("/api/v1/meetings", json={**body, "token_limit": 500, "max_rounds": 3}).json()
    assert stopped["status"] == "stopped_budget" and stopped["summary"] is None
    assert client.post("/api/v1/meetings", json={**body, "participants": ["cio", "nobody"]}).status_code == 404


def test_policy_versions_and_ceo_activation(client):
    draft = client.post("/api/v1/policies", json={"key": "risk.paper", "value": {"currency": "KRW", "max_order_value": "100000"},
                                                   "description": "테스트 한도"}).json()
    assert draft["status"] == "draft" and draft["version"] == 1
    by_ai = {"key": "risk.paper", "value": {"currency": "KRW", "max_order_value": "1"}, "description": "x", "created_by": "cio"}
    assert client.post("/api/v1/policies", json=by_ai).status_code == 403
    url = "/api/v1/policies/risk.paper/versions/1/activate"
    assert client.post(url, json={"actor": "cio", "note": "x"}).status_code == 403
    assert client.post(url, json={"actor": "ceo", "note": "승인"}).json()["status"] == "active"
    client.post("/api/v1/policies", json={"key": "risk.paper", "value": {"currency": "KRW", "max_order_value": "200000"},
                                          "description": "상향"})
    client.post("/api/v1/policies/risk.paper/versions/2/activate", json={"actor": "ceo", "note": "상향 승인"})
    assert client.get("/api/v1/policies/risk.paper/active").json()["version"] == 2
    assert [p["status"] for p in client.get("/api/v1/policies?key=risk.paper").json()] == ["active", "retired"]
    assert client.post("/api/v1/policies", json={"key": "risk.paper", "value": {"currency": "EUR", "max_order_value": "1"},
                                                 "description": "x"}).status_code == 400


def test_decision_blocked_by_risk_policy(client):
    orders = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/context"):
            return httpx.Response(200, json={"instrument_id": "XKRX:005930", "currency": "KRW", "indicators": {"close": "70000"}})
        orders.append(1)
        return httpx.Response(201, json={"id": "p1", "status": "filled"})

    app.state.analytics_client = AnalyticsClient("http://analytics", transport=httpx.MockTransport(handler))
    client.post("/api/v1/policies", json={"key": "risk.paper", "value": {"currency": "KRW", "max_order_value": "100000"},
                                          "description": "한도"})
    client.post("/api/v1/policies/risk.paper/versions/1/activate", json={"actor": "ceo", "note": "ok"})
    decision = client.post("/api/v1/decisions", json={
        "employee_id": "cio", "instrument_id": "XKRX:005930", "action": "BUY", "quantity": 2, "rationale": "r",
        "evidence": [{"type": "note"}], "paper_account_id": str(uuid.uuid4())}).json()
    client.post(f"/api/v1/decisions/{decision['id']}/review", json={"reviewer_id": "risk-manager", "approve": True, "note": "ok"})
    executed = client.post(f"/api/v1/decisions/{decision['id']}/execute").json()
    assert executed["status"] == "execution_failed" and "exceeds" in executed["execution"]["error"]
    assert orders == []


def _analytics(prompts=None):
    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path.endswith("/mentions"):
            return httpx.Response(200, json=[{"instrument_id": "XKRX:005930"}])
        if path.endswith("/context"):
            return httpx.Response(200, json={"instrument_id": "XKRX:005930", "name": "삼성전자", "currency": "KRW", "last_trade_date": "2026-12-23",
                                             "data_source": "kis", "indicators": {"close": "70000"}})
        return httpx.Response(200, json=[])
    return AnalyticsClient("http://analytics", transport=httpx.MockTransport(handler))


def _work(client, provider=None):
    """worker가 업무 하나를 처리한 것과 같다."""
    from frontier_core.db import session_factory
    from frontier_core.context.gather import Limits
    from frontier_core.meetings.service import settle_abandoned
    from frontier_core.providers.mock import MockProvider
    from frontier_core.tasks import service
    from frontier_core.tasks.executor import execute_task

    async def scenario():
        async with session_factory()() as session:
            task = await service.claim_next(session, "w")
            if task is not None:
                await execute_task(session, provider or MockProvider(), task, analytics_client=_analytics(), limits=Limits(instruments=3))
            return await settle_abandoned(session)
    return client.portal.call(scenario)


def test_background_meeting_shares_references(client):
    body = {"topic": "삼성전자 비중", "participants": ["market-analyst", "risk-manager"], "max_rounds": 1, "background": True}
    created = client.post("/api/v1/meetings", json=body)
    assert created.status_code == 202 and created.json()["status"] == "queued" and created.json()["messages"] == []
    assert _work(client) == 0
    meeting = client.get(f"/api/v1/meetings/{created.json()['id']}").json()
    assert meeting["status"] == "completed" and len(meeting["messages"]) == 3
    assert "종가 70,000 KRW" in meeting["context"]["references"][0]
    task = client.get(f"/api/v1/tasks/{meeting['task_id']}").json()
    assert task["kind"] == "meeting" and task["status"] == "succeeded" and task["result"] == meeting["summary"]


def test_background_meeting_failure_and_cancel(client):
    from frontier_core.providers.mock import MockProvider

    body = {"topic": "t", "participants": ["market-analyst", "risk-manager"], "background": True}
    failed = client.post("/api/v1/meetings", json=body).json()
    _work(client, MockProvider(fail=True))
    assert client.get(f"/api/v1/meetings/{failed['id']}").json()["status"] == "failed"
    assert client.get(f"/api/v1/tasks/{failed['task_id']}").json()["status"] == "failed"
    cancelled = client.post("/api/v1/meetings", json=body).json()
    client.post(f"/api/v1/tasks/{cancelled['task_id']}/cancel")
    assert _work(client) == 1
    assert client.get(f"/api/v1/meetings/{cancelled['id']}").json()["status"] == "failed"
