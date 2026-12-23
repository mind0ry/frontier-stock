"""execution 모드 판단 통합 테스트(실제 PostgreSQL, execution은 가짜 서버): 정책 버전 고정, 전송·재조회, 결과 이벤트, 응답 유실, 계좌 차단 업무."""

import json
import uuid
from datetime import datetime, timezone

import httpx
import pytest

from frontier_core.clients.execution import ExecutionClient
from frontier_core.main import app

ACCOUNT = str(uuid.uuid4())


class FakeExecution:
    """order가 예외면 던지고, 정수면 그 상태 코드로 답한다."""

    def __init__(self):
        self.policy: int | None = 7
        self.order: dict | int | Exception = {}
        self.sent: list[tuple[str, dict]] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if request.url.path == f"/api/v1/accounts/{ACCOUNT}":
            return httpx.Response(200, json={"currency": "KRW", "mode": "broker_mock"})
        if request.url.path == "/api/v1/risk-policies/active":
            return httpx.Response(200, json={"version": self.policy}) if self.policy else httpx.Response(404)
        self.sent.append((request.headers["idempotency-key"], json.loads(request.content)))
        if isinstance(self.order, Exception):
            raise self.order
        if isinstance(self.order, int):
            return httpx.Response(self.order)
        return httpx.Response(202, json={"id": "order-1", "status": "accepted", "filled_quantity": 0, "avg_fill_price": None,
                                         "error": None, "violations": [], **self.order})


@pytest.fixture
def execution(client):
    fake = FakeExecution()
    original = app.state.execution_client, app.state.analytics_client
    app.state.execution_client = ExecutionClient("http://execution", transport=httpx.MockTransport(fake))
    app.state.analytics_client = None
    yield fake
    app.state.execution_client, app.state.analytics_client = original


def propose(client, **extra):
    return client.post("/api/v1/decisions", json={
        "employee_id": "cio", "instrument_id": "XKRX:005930", "action": "BUY", "quantity": 10, "rationale": "테스트",
        "evidence": [{"type": "note", "value": "근거"}], "mode": "execution", "execution_account_id": ACCOUNT, **extra})


def review(client, decision, approve=True):
    return client.post(f"/api/v1/decisions/{decision['id']}/review",
                       json={"reviewer_id": "risk-manager", "approve": approve, "note": "검토"})


def execute(client, decision):
    return client.post(f"/api/v1/decisions/{decision['id']}/execute")


def event(client, decision=None, type_="order_finished", event_id=None, **payload):
    if type_ == "order_finished":
        payload = {"order_id": "order-1", "account_id": ACCOUNT, "client_ref": f"decision:{decision['id']}", "side": "buy",
                   "quantity": 10, "status": "filled", "filled_quantity": 10, "avg_fill_price": "1000.5", "error": None,
                   "violations": [], **payload}
    return client.post("/api/v1/events", json={
        "event_id": event_id or str(uuid.uuid4()), "schema_version": "1", "source_service": "execution", "type": type_,
        "instrument_id": None, "occurred_at": datetime.now(timezone.utc).isoformat(), "synthetic": True,
        "payload": payload, "trace_id": None})


def approved(client):
    decision = propose(client).json()
    response = review(client, decision)
    assert response.status_code == 200, response.text
    return response.json()


def current(client, decision):
    return client.get(f"/api/v1/decisions/{decision['id']}").json()


def test_order_is_submitted_then_finished_by_event(client, execution):
    decision = approved(client)
    assert decision["execution"] == {"account_mode": "broker_mock", "policy_version": 7}
    execution.policy = 8  # 승인 뒤에 정책이 바뀌어도 승인 당시 버전을 보낸다 (거절 여부는 execution이 정한다)
    assert execute(client, decision).json()["status"] == "submitted"
    key, body = execution.sent[0]
    assert key == body["client_ref"] == f"decision:{decision['id']}"
    assert (body["policy_version"], body["side"], body["quantity"]) == (7, "buy", 10)

    event_id = str(uuid.uuid4())
    assert event(client, decision, event_id=event_id).json()["disposition"] == "decision_updated"
    done = current(client, decision)
    assert done["status"] == "executed"
    assert (done["execution"]["fill_price"], done["execution"]["filled_quantity"]) == ("1000.5", 10)
    assert done["execution"]["policy_version"] == 7
    assert event(client, decision, event_id=event_id).json()["duplicate"] is True
    # 늦게 온 다른 결과가 끝난 판단을 바꾸지 않는다
    assert event(client, decision, status="cancelled", filled_quantity=0).json()["disposition"] == "already_final"
    assert current(client, decision)["status"] == "executed" and execute(client, decision).status_code == 409


def test_lost_response_leaves_decision_retryable(client, execution):
    decision = approved(client)
    for failure in (httpx.ReadTimeout("timeout"), 503, 401):
        execution.order = failure
        assert execute(client, decision).status_code == 502
        assert current(client, decision)["status"] == "approved"
    # 응답은 놓쳤지만 이벤트가 먼저 도착한 경우
    event(client, decision, status="cancelled", filled_quantity=4)
    done = current(client, decision)
    assert done["status"] == "executed" and done["execution"]["filled_quantity"] == 4


def test_execute_again_refreshes_submitted_order(client, execution):
    decision = approved(client)
    execute(client, decision)
    execution.order = {"status": "filled", "filled_quantity": 10, "avg_fill_price": "999"}
    assert execute(client, decision).json()["status"] == "executed"
    assert len({key for key, _ in execution.sent}) == 1


@pytest.mark.parametrize(("order", "status", "reason"), [
    ({"status": "rejected", "violations": [{"code": "market_closed", "message": "market is closed"}]}, "execution_failed", "market is closed"),
    ({"status": "shadowed"}, "shadowed", None),
])
def test_immediate_results(client, execution, order, status, reason):
    execution.order = order
    done = execute(client, approved(client)).json()
    assert done["status"] == status and done["execution"]["reject_reason"] == reason


def test_refused_request_fails(client, execution):
    execution.order = 422
    done = execute(client, approved(client)).json()
    assert done["status"] == "execution_failed" and done["execution"]["status_code"] == 422


def test_approval_needs_policy_and_service(client, execution):
    decision = propose(client).json()
    execution.policy = None
    assert review(client, decision).status_code == 409
    app.state.execution_client = None
    assert review(client, decision).status_code == 502
    assert current(client, decision)["status"] == "proposed"
    assert review(client, decision, approve=False).json()["status"] == "rejected"  # 거절에는 필요 없다


def test_account_must_match_mode(client, execution):
    assert propose(client, execution_account_id=None).status_code == 422
    assert propose(client, paper_account_id=ACCOUNT).status_code == 422
    assert propose(client, mode="paper").status_code == 422
    assert propose(client, mode="live").status_code == 422


def test_unrelated_and_malformed_events(client, execution):
    decision = approved(client)
    for change in ({"client_ref": None}, {"client_ref": "decision:zzz"}, {"client_ref": f"decision:{uuid.uuid4()}"},
                   {"account_id": str(uuid.uuid4())}):
        assert event(client, decision, **change).json()["disposition"] == "ignored_unknown_order"
    assert current(client, decision)["status"] == "approved"
    assert event(client, decision, status="live").status_code == 422
    assert event(client, type_="account_blocked", account_id=ACCOUNT).status_code == 422


def test_overview_for_web(client, execution, monkeypatch):
    replies = {"/api/v1/kill-switch": {"engaged": True}, "/api/v1/accounts": [{"id": "a"}], "/api/v1/order-intents": [{"id": "o"}]}
    monkeypatch.setattr(app.state, "execution_client", ExecutionClient("http://execution", transport=httpx.MockTransport(
        lambda request: httpx.Response(200, json=replies[request.url.path]))))
    body = client.get("/api/v1/market/execution").json()
    assert body == {"available": True, "kill_switch": {"engaged": True}, "accounts": [{"id": "a"}], "orders": [{"id": "o"}]}
    for broken in (ExecutionClient("http://execution", transport=httpx.MockTransport(lambda request: httpx.Response(503))), None):
        monkeypatch.setattr(app.state, "execution_client", broken)
        assert client.get("/api/v1/market/execution").json()["available"] is False


def test_blocked_account_creates_risk_task(client, execution):
    receipt = event(client, type_="account_blocked", account_id=ACCOUNT, account_name="모의 1", reason="cash differs").json()
    assert receipt["disposition"] == "task_created"
    task = client.get(f"/api/v1/tasks/{receipt['task_id']}").json()
    assert task["employee_id"] == "risk-manager" and "cash differs" in task["instruction"]
