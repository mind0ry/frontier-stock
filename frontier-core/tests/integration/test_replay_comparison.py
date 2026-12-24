"""재생 비교 통합 테스트: 이벤트를 하나씩 처리하는 순서, 실행별 격리, 규칙 신호 구분, 중단·오류 뒤 재개, 취소 (실제 PostgreSQL 필요, analytics와 AI는 가짜)."""

import json
import uuid
from datetime import datetime

import httpx
import pytest
from sqlalchemy import text

from frontier_core.context.gather import Limits
from frontier_core.clients.analytics import AnalyticsClient
from frontier_core.db import session_factory
from frontier_core.decisions.routes import plan_decisions
from frontier_core.main import app
from frontier_core.replay.service import advance_comparisons
from frontier_core.tasks import service
from frontier_core.tasks.executor import execute_task
from test_ai_decisions_api import BUY, SAMSUNG, Provider, _event, _run

URL = "/api/v1/replay-comparisons"
SOURCE = "csv-test"
BODY = {"currency": "KRW", "start": "2025-03-01", "end": "2025-06-30", "data_source": SOURCE, "initial_cash": "10000000",
        "instrument_ids": [SAMSUNG], "strategy": "momentum"}
END = "2025-06-30T11:00:00+00:00"
DAYS = ("2025-03-03", "2025-03-04")


class Fake:
    """계좌별 가상 시계와 주문을 가진 가짜 analytics."""

    def __init__(self):
        self.clocks, self.orders, self.log, self.fail = {}, {}, [], {}

    def client(self) -> AnalyticsClient:
        return AnalyticsClient("http://analytics", transport=httpx.MockTransport(self.handle))

    def handle(self, request: httpx.Request) -> httpx.Response:
        path, body = request.url.path, json.loads(request.content or b"{}")
        self.log.append((request.method, path, dict(request.url.params), body))
        for part, status in self.fail.items():
            if part in path and request.method == "POST":
                return httpx.Response(status, json={"detail": "재현"})
        if path.endswith("/decision-comparisons"):
            run = body["comparison_id"]
            accounts = {role: str(uuid.uuid5(uuid.UUID(run), role)) for role in ("index", "quant", "ai", "quant_ai")}
            self.clocks = self.clocks or dict.fromkeys(accounts.values(), "2025-02-28T15:00:00+00:00")
            events = [{"event_id": str(uuid.uuid5(uuid.UUID(run), day)), "schema_version": "1", "source_service": "analytics",
                       "type": "price_jump", "instrument_id": SAMSUNG, "trade_date": day, "occurred_at": f"{day}T07:00:00Z",
                       "available_at": f"{day}T07:00:00Z", "synthetic": False, "data_source": SOURCE, "payload": {}, "trace_id": run,
                       "mode": "replay", "replay_run_id": run, "as_of": f"{day}T07:00:00Z"} for day in DAYS]
            if "disclosure" in body["event_types"]:
                events[1] |= {"type": "disclosure", "data_source": "opendart", "payload": {"title": "단일판매ㆍ공급계약체결", "category": "contract"}}
            return httpx.Response(200, json={"replay_run_id": run, "start_at": "2025-02-28T15:00:00+00:00", "end_at": END,
                                             "synthetic": False, "accounts": accounts, "events": events, "warnings": []})
        if path.endswith("/paper/comparison"):
            return httpx.Response(200, json={"currency": "KRW", "start": "2025-03-03", "end": "2025-06-30", "days": 80, "accounts": [
                {"account_id": i, "return": "0"} for i in request.url.params.get_list("account_id")]})
        if "/signals/" in path:
            return httpx.Response(200, json={"instrument_id": SAMSUNG, "strategy": "momentum", "signal": "1", "instruments": 1,
                                             "as_of_trade_date": "2025-03-03", "data_source": SOURCE, "warnings": []})
        if path.endswith("/context"):
            return httpx.Response(200, json={"instrument_id": SAMSUNG, "name": "삼성전자", "currency": "KRW", "last_trade_date": "2025-03-03",
                                             "data_source": SOURCE, "synthetic": False, "indicators": {"close": "70000"}, "financials": []})
        if path.endswith("/paper/orders"):
            self.orders[request.headers["Idempotency-Key"]] = body
            return httpx.Response(201, json={"id": "o", "status": "pending", "filled_quantity": 0})
        if path.endswith("/orders") or "/paper/accounts/" not in path:
            return httpx.Response(200, json=[])
        account = path.split("/")[5]
        if path.endswith("/advance"):
            self.clocks[account] = max(self.clocks[account], body["to"], key=datetime.fromisoformat)
        return httpx.Response(200, json={"id": account, "currency": "KRW", "cash": "10000000", "equity": "10000000", "strategy": None,
                                         "replay_clock": self.clocks[account], "positions": []})


def _cycle(fake: Fake, provider: Provider) -> str | None:
    """worker 한 바퀴. 반환: 처리한 업무 종류."""
    async def run():
        async with session_factory()() as session:
            await plan_decisions(session)
            await advance_comparisons(session, fake.client())
            task = await service.claim_next(session, "test")
            return task and (await execute_task(session, provider, task, analytics_client=fake.client(), limits=Limits(instruments=1))).kind
    return _run(run)


def _answers():
    """분석 1건과 두 계좌의 매수 판단이 이벤트마다 반복된다."""
    return Provider(*["분석", BUY, BUY] * len(DAYS))


def _start(client, **extra) -> str:
    response = client.post(URL, json={**BODY, **extra})
    assert response.status_code == 202, response.text
    return response.json()["id"]


def test_events_are_decided_one_by_one_and_compared(client, migrated_db):
    key = {"Idempotency-Key": "one"}
    run_id = client.post(URL, json=BODY, headers=key).json()["id"]
    again = client.post(URL, json=BODY, headers=key)
    assert again.status_code == 200 and again.json()["id"] == run_id
    assert client.post(URL, json={**BODY, "strategy": "sma_cross"}, headers=key).status_code == 409
    fake, provider = Fake(), _answers()
    kinds = [_cycle(fake, provider) for _ in range(24)]
    assert [k for k in kinds if k] == ["analysis", "decision", "decision"] * 2 and provider.answers == []
    done = client.get(f"{URL}/{run_id}").json()
    assert done["status"] == "succeeded" and done["next_event"] == done["events_total"] == 2
    assert done["result"]["failures"] == {"analysis": 0, "decision": 0, "order": 0} and done["warnings"] == []
    usage = {a["account_id"]: a["ai_usage"]["decisions"] for a in done["result"]["comparison"]["accounts"]}
    roles = done["accounts"]
    assert usage == {roles["index"]: 0, roles["quant"]: 0, roles["ai"]: 2, roles["quant_ai"]: 2}
    assert set(fake.clocks.values()) == {END} and len(fake.orders) == 4

    # 규칙 신호는 정량+AI 계좌의 판단에만 붙는다
    with migrated_db.begin() as conn:
        rows = conn.execute(text("SELECT params, as_of FROM tasks WHERE kind = 'decision' ORDER BY as_of")).all()
    assert [r.as_of.date().isoformat() for r in rows] == ["2025-03-03"] * 2 + ["2025-03-04"] * 2
    assert {r.params["paper_account_id"]: r.params.get("signal_account_id") for r in rows} == {
        roles["ai"]: None, roles["quant_ai"]: roles["quant"]}
    prompts = [r.messages[-1].content for r in provider.requests]
    assert [("[정량 신호]" in p) for p in prompts].count(True) == 2
    # 시장 자료는 요청한 출처로만 조회한다
    contexts = [params for _, path, params, _ in fake.log if path.endswith("/context")]
    assert contexts and all(p["data_source"] == SOURCE for p in contexts)
    # 끝난 비교의 연결은 꺼지고 사람이 바꿀 수 없다
    assert {(r["enabled"], r["replay_run_id"]) for r in client.get("/api/v1/decisions/routes").json()} == {(False, run_id)}
    app.state.analytics_client = fake.client()
    assert client.put(f"/api/v1/decisions/routes/{roles['ai']}", json={}).status_code == 409


def test_other_replays_do_not_mix(client, migrated_db):
    other, fake = str(uuid.uuid4()), Fake()
    fake.clocks = {other: "2025-01-01T00:00:00+00:00"}
    app.state.analytics_client = fake.client()
    assert client.put(f"/api/v1/decisions/routes/{other}", json={"auto_execute": True}).status_code == 200
    fake.clocks = {}
    _start(client)
    provider = Provider(*[lambda prompt: json.dumps(BUY) if "size_percent" in prompt else "분석"] * 12)
    _cycle(fake, provider)  # 준비
    _event(client, "2025-03-03T09:00:00Z")  # 비교와 무관한 재생 이벤트
    fake.clocks[other] = "2025-01-01T00:00:00+00:00"
    for _ in range(24):
        _cycle(fake, provider)
    with migrated_db.begin() as conn:
        counts = dict(conn.execute(text("SELECT paper_account_id = :other, count(*) FROM decisions GROUP BY 1"), {"other": other}).tuples().all())
    assert counts == {True: 1, False: 4}


def test_unconfirmed_order_blocks_next_event(client):
    run_id, fake, provider = _start(client), Fake(), _answers()
    _cycle(fake, provider)  # 준비
    fake.fail = {"/paper/orders": 503}
    for _ in range(6):
        _cycle(fake, provider)
    waiting = client.get(f"{URL}/{run_id}").json()
    # 첫 이벤트의 주문이 접수됐는지 모르므로 다음 이벤트를 넣지 않는다
    assert (waiting["status"], waiting["next_event"], len(provider.answers)) == ("running", 1, 3)
    fake.fail = {}
    for _ in range(20):
        _cycle(fake, provider)
    done = client.get(f"{URL}/{run_id}").json()
    assert done["status"] == "succeeded" and done["result"]["failures"]["order"] == 0 and len(fake.orders) == 4


@pytest.mark.parametrize(("status", "expected"), [(400, "failed"), (503, "preparing")])
def test_prepare_errors(client, status, expected):
    run_id, fake = _start(client), Fake()
    fake.fail = {"/decision-comparisons": status}
    _cycle(fake, Provider())
    assert client.get(f"{URL}/{run_id}").json()["status"] == expected
    fake.fail = {}
    _cycle(fake, Provider())
    assert client.get(f"{URL}/{run_id}").json()["status"] == ("failed" if status == 400 else "running")


def test_rejected_answers_are_reported(client, migrated_db):
    run_id, fake = _start(client), Fake()
    provider = Provider(*[lambda prompt: "형식이 틀린 답" if "size_percent" in prompt else "분석"] * 20)
    for _ in range(40):
        _cycle(fake, provider)
        with migrated_db.begin() as conn:
            conn.execute(text("UPDATE tasks SET run_after = now()"))
    done = client.get(f"{URL}/{run_id}").json()
    assert done["status"] == "succeeded" and done["result"]["failures"]["decision"] == 4
    assert done["warnings"][0]["code"] == "incomplete_decisions" and fake.orders == {}


def test_cancel_stops_remaining_work(client):
    run_id, fake = _start(client), Fake()
    _cycle(fake, Provider())

    async def feed():
        async with session_factory()() as session:
            return await advance_comparisons(session, fake.client())

    assert _run(feed)
    assert [t["status"] for t in client.get("/api/v1/tasks").json()] == ["queued"]
    assert client.post(f"{URL}/{run_id}/cancel").json()["status"] == "cancelled"
    assert [t["status"] for t in client.get("/api/v1/tasks").json()] == ["cancelled"]
    assert _cycle(fake, Provider()) is None and client.post(f"{URL}/{run_id}/cancel").status_code == 409
    assert client.post(URL, json={**BODY, "employee_id": "market-analyst"}).status_code == 403


def test_disclosure_uses_price_source_of_the_comparison(client, migrated_db):
    run_id, fake, provider = _start(client, event_types=["volume_spike", "disclosure", "price_jump"]), Fake(), _answers()
    for _ in range(24):
        _cycle(fake, provider)
    done = client.get(f"{URL}/{run_id}").json()
    assert done["status"] == "succeeded" and done["request"]["event_types"] == ["disclosure", "price_jump", "volume_spike"]
    with migrated_db.begin() as conn:
        rows = conn.execute(text("SELECT employee_id, params->>'data_source' FROM tasks WHERE kind = 'analysis' ORDER BY as_of")).tuples().all()
    # 공시의 출처는 opendart지만 시세는 비교 요청의 출처로 본다
    assert rows == [("market-analyst", SOURCE), ("company-analyst", SOURCE)]
    contexts = [params for _, path, params, _ in fake.log if path.endswith("/context")]
    assert contexts and all(p["data_source"] == SOURCE for p in contexts)
