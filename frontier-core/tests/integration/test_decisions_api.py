"""투자 판단 통합 테스트 (실제 PostgreSQL 필요, analytics는 가짜 클라이언트): 권한, 독립 리스크 검토, 모의 주문 실행·멱등 키, 상태 흐름."""

import uuid

import httpx

from frontier_core.clients.analytics import AnalyticsClient
from frontier_core.main import app

ACCOUNT = str(uuid.uuid4())
EVIDENCE = [{"type": "note", "value": "테스트 근거"}]


def _fake_analytics(orders: list):
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/context"):
            return httpx.Response(200, json={"instrument_id": "XKRX:005930", "indicators": {"close": "70000"}})
        orders.append(request.headers.get("idempotency-key"))
        return httpx.Response(201, json={"id": "paper-1", "status": "filled", "fill_price": "70035"})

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
