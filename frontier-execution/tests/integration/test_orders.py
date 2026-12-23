"""주문 흐름 통합 테스트(실제 PostgreSQL): 접수·멱등·동시 접수, 체결 반영, 응답 유실·중단 복구, 취소, 긴급 정지, 계좌 대조, 감사 기록."""

import os
import pathlib
import subprocess
import sys
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from decimal import Decimal as D

import pytest

URL = os.getenv("EXECUTION_TEST_DATABASE_URL")
pytestmark = [pytest.mark.integration, pytest.mark.skipif(not URL, reason="EXECUTION_TEST_DATABASE_URL not set")]
ROOT = pathlib.Path(__file__).resolve().parents[2]
SAMSUNG = "XKRX:005930"


class FakeMarket:
    """항상 거래일이고 어제 종가가 1000원인 시장. price=None이면 시세를 확인할 수 없는 상태."""

    price: D | None = D(1000)

    def quote(self, instrument_id, include_synthetic):
        from frontier_execution.risk.rules import Quote

        day = (datetime.now(timezone.utc) + timedelta(hours=9)).date()
        return Quote(self.price, "KRW", day, "test", False) if self.price else None

    def is_session(self, calendar, day):
        return True


@pytest.fixture(scope="module", autouse=True)
def database():
    env = {**os.environ, "DATABASE_URL": URL}
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=ROOT, env=env, check=True)
    os.environ["DATABASE_URL"] = URL
    from frontier_execution import config, db

    for cached in (config.get_settings, db.get_engine, db._session_factory):
        cached.cache_clear()


@pytest.fixture
def env():
    from fastapi.testclient import TestClient
    from sqlalchemy import text

    from frontier_execution.api.routes import get_market
    from frontier_execution.brokers.sim import SimBroker
    from frontier_execution.config import get_settings
    from frontier_execution.db import _session_factory, get_engine
    from frontier_execution.main import app

    with get_engine().begin() as conn:
        # TRUNCATE는 행 트리거를 타지 않는다 (테스트 DB 정리용)
        conn.execute(text("TRUNCATE accounts, positions, order_intents, fills, risk_policies, audit_log, event_outbox, "
                          "sim_accounts, sim_orders, sim_fills CASCADE"))
        conn.execute(text("UPDATE kill_switch SET engaged = false"))

    class Env:
        client = TestClient(app)
        market = FakeMarket()
        sessions = staticmethod(_session_factory())
        settings = get_settings()

        def __init__(self):
            self.broker = SimBroker(self.sessions, self.settings)
            self.policy = self.new_policy()
            self.account = self.new_account()

        def new_policy(self, **over):
            body = {"currency": "KRW", "max_order_amount": "500000", "max_position_amount": "800000", "max_daily_loss": "50000",
                    "max_daily_buy_orders": 20, "max_quote_age_days": 4, "require_market_hours": False,
                    "approved_by": "ceo", "note": "test limits", **over}
            response = self.client.post("/api/v1/risk-policies", json=body)
            assert response.status_code == 201, response.text
            return response.json()["version"]

        def new_account(self, mode="broker_mock"):
            response = self.client.post("/api/v1/accounts", json={
                "name": uuid.uuid4().hex, "mode": mode, "currency": "KRW", "initial_cash": "1000000"})
            assert response.status_code == 201, response.text
            return response.json()["id"]

        def order(self, side="buy", quantity=100, key=None, expect=202, **over):
            body = {"account_id": self.account, "instrument_id": SAMSUNG, "side": side, "quantity": quantity,
                    "policy_version": self.policy, "strategy_version": "manual-v1", **over}
            response = self.client.post("/api/v1/order-intents", json=body, headers={"Idempotency-Key": key or uuid.uuid4().hex})
            assert response.status_code == expect, response.text
            return response.json()

        def intent(self, intent):
            return self.client.get(f"/api/v1/order-intents/{intent['id']}").json()

        def state(self):
            return self.client.get(f"/api/v1/accounts/{self.account}").json()

        def cycle(self, broker=None, **settings):
            from frontier_execution.orders.executor import run_cycle

            return run_cycle(self.sessions, broker or self.broker, self.settings.model_copy(update=settings))

        def reconcile(self):
            from frontier_execution.orders.reconcile import reconcile_all

            return reconcile_all(self.sessions, self.broker)

    app.dependency_overrides[get_market] = lambda: Env.market
    yield Env()
    app.dependency_overrides.clear()


def rejected(intent):
    assert intent["status"] == "rejected", intent
    return [v["code"] for v in intent["violations"]]


def test_buy_and_sell_update_ledger_and_match_broker(env):
    buy = env.order()
    assert buy["status"] == "accepted" and env.state()["cash"] == "1000000"  # 접수만으로는 아무것도 보내지 않는다
    env.cycle()
    done = env.intent(buy)
    assert (done["status"], done["filled_quantity"], done["fills"][0]["price"]) == ("filled", 100, "1000.5")
    # 100주 x 1000.5 + 수수료 15.0075
    assert env.state()["cash"] == "899934.9925" and env.state()["positions"][0]["quantity"] == 100
    sell = env.order("sell", 40)
    env.cycle()
    fill = env.intent(sell)["fills"][0]
    assert fill["price"] == "999.5" and D(fill["tax"]) == D("71.964") and D(fill["realized_pnl"]) < 0
    assert env.state()["positions"][0]["quantity"] == 60
    listed = env.client.get("/api/v1/accounts").json()
    assert [(a["id"], a["positions"][0]["quantity"]) for a in listed] == [(env.account, 60)]
    assert env.cycle() is False  # 다시 돌려도 체결이 중복 반영되지 않는다
    assert env.reconcile() == {"matched": 1} and env.state()["blocked_reason"] is None


def test_idempotency_key(env):
    first = env.order(key="k1")
    assert env.order(key="k1", expect=200)["id"] == first["id"]
    env.order(key="k1", quantity=1, expect=409)
    env.cycle()
    assert env.order(key="k1", expect=200)["status"] == "filled"
    assert env.state()["positions"][0]["quantity"] == 100


def test_concurrent_orders_cannot_spend_the_same_cash(env):
    """각각은 현금 안에 들지만 합치면 넘는 주문을 동시에 넣는다."""
    barrier = threading.Barrier(6)

    def place(i):
        barrier.wait()
        return env.order(quantity=400, instrument_id=f"XKRX:00000{i}")["status"]

    with ThreadPoolExecutor(6) as pool:
        statuses = list(pool.map(place, range(6)))
    assert sorted(statuses) == ["accepted"] * 2 + ["rejected"] * 4


def test_concurrent_same_key_creates_one_order(env):
    barrier = threading.Barrier(5)

    def place(_):
        barrier.wait()
        response = env.client.post("/api/v1/order-intents", headers={"Idempotency-Key": "same"}, json={
            "account_id": env.account, "instrument_id": SAMSUNG, "side": "buy", "quantity": 1,
            "policy_version": env.policy, "strategy_version": "v1"})
        return response.status_code, response.json()["id"]

    with ThreadPoolExecutor(5) as pool:
        results = list(pool.map(place, range(5)))
    assert sorted(code for code, _ in results) == [200] * 4 + [202] and len({i for _, i in results}) == 1


def test_rejections_are_recorded(env):
    assert rejected(env.order(quantity=600)) == ["max_order_amount"]
    assert rejected(env.order("sell", 1)) == ["insufficient_position"]
    env.order()
    assert rejected(env.order()) == ["duplicate_open_order"]
    old, env.policy = env.policy, env.new_policy()
    assert rejected(env.order(policy_version=old, instrument_id="XKRX:000660")) == ["policy_version_mismatch"]
    env.market.price = None
    try:
        assert rejected(env.order(instrument_id="XKRX:000660")) == ["quote_unavailable"]
    finally:
        env.market.price = D(1000)
    assert len(env.client.get("/api/v1/order-intents", params={"status": "rejected"}).json()) == 5


def test_daily_loss_limit_blocks_buys_only(env):
    env.policy = env.new_policy(max_daily_loss="10")
    env.order()
    env.cycle()  # 매수 수수료만으로 한도 10원을 넘는다
    assert rejected(env.order()) == ["max_daily_loss"]
    assert env.order("sell", 100)["status"] == "accepted"


def test_shadow_account_never_reaches_broker(env):
    env.account = env.new_account("shadow")
    intent = env.order()
    assert intent["status"] == "shadowed" and env.cycle() is False
    assert env.broker.get_order(intent["id"]) is None and env.state()["cash"] == "1000000"


def test_lost_response_is_resolved_by_query_not_resend(env):
    """증권사는 접수했지만 응답이 유실된 경우: 다시 보내지 않고 조회로 체결을 찾는다."""
    from frontier_execution.brokers.base import BrokerUnavailable
    from frontier_execution.brokers.sim import SimBroker

    class LostResponse(SimBroker):
        submits = 0

        def submit(self, order):
            LostResponse.submits += 1
            super().submit(order)
            raise BrokerUnavailable("timeout")

        def get_order(self, client_order_id):
            raise BrokerUnavailable("timeout")

    broker = LostResponse(env.sessions, env.settings)
    intent = env.order()
    env.cycle(broker)
    env.cycle(broker)
    assert env.intent(intent)["status"] == "submitting" and LostResponse.submits == 1
    env.cycle()
    assert env.intent(intent)["status"] == "filled" and env.state()["positions"][0]["quantity"] == 100


def test_crash_before_send_is_closed_without_resend(env):
    from frontier_execution.orders.executor import _start_submission

    intent = env.order()
    with env.sessions() as session:
        _start_submission(session, uuid.UUID(intent["id"]), env.settings)  # 전송 직전에 죽었다고 본다
    env.cycle()
    assert env.intent(intent)["status"] == "submitting"  # 늦게 도착할 수 있어 기다린다
    env.cycle(submit_grace_seconds=0)
    assert env.intent(intent)["status"] == "not_at_broker" and env.broker.get_order(intent["id"]) is None


def test_broker_rejection(env):
    from frontier_execution.brokers.base import BrokerRejected
    from frontier_execution.brokers.sim import SimBroker

    class Rejecting(SimBroker):
        def submit(self, order):
            raise BrokerRejected("not tradable")

    intent = env.order()
    env.cycle(Rejecting(env.sessions, env.settings))
    assert (env.intent(intent)["status"], env.intent(intent)["error"]) == ("broker_rejected", "not tradable")


def test_partial_fill_then_cancel(env):
    """지정가 미체결 주문이 일부만 체결된 뒤 취소되면 체결된 만큼만 남는다."""
    from frontier_execution.storage.models import SimFill

    intent = env.order(limit_price="900")
    env.cycle()
    assert env.intent(intent)["status"] == "submitted"
    with env.sessions() as session:
        session.add(SimFill(id="part-1", client_order_id=intent["id"], quantity=30, price=D(900), fee=D(4), tax=D(0),
                            filled_at=datetime.now(timezone.utc)))
        session.commit()
    env.cycle()
    assert env.intent(intent)["status"] == "partially_filled"
    url = f"/api/v1/order-intents/{intent['id']}/cancel"
    assert env.client.post(url, json={"actor": "ceo", "reason": "test"}).json()["cancel_requested"] is True
    env.cycle()
    done = env.intent(intent)
    assert (done["status"], done["filled_quantity"]) == ("cancelled", 30)
    assert env.state()["cash"] == "972996" and env.reconcile() == {"matched": 1}
    assert env.client.post(url, json={"actor": "ceo", "reason": "again"}).status_code == 409


def test_volume_limits_fills_and_rest_expires(env, monkeypatch):
    """평균 거래량 300주의 10%인 30주까지만 체결되고, 나머지는 대기하다가 다음 날 만료된다."""
    from dataclasses import replace

    from frontier_execution.brokers.sim import SimBroker

    plain = env.market.quote
    monkeypatch.setattr(env.market, "quote", lambda *args: replace(plain(*args), avg_volume=D(300)))
    intent = env.order(quantity=100)
    env.cycle()
    env.cycle()  # 다시 조회해도 더 체결되지 않는다
    partial = env.intent(intent)
    assert (partial["status"], partial["filled_quantity"], partial["finished_at"]) == ("partially_filled", 30, None)
    assert D(partial["fills"][0]["fee"]) == D("4.50225")  # 체결된 수량에만 비용이 붙는다
    assert rejected(env.order(quantity=1)) == ["duplicate_open_order"]
    # 같은 날에는 매도도 남은 한도(0주)를 함께 쓴다
    sell = env.order("sell", 10)
    env.cycle()
    assert env.intent(sell)["status"] == "submitted" and env.reconcile() == {"matched": 1}

    tomorrow = SimBroker(env.sessions, env.settings, clock=lambda: datetime.now(timezone.utc) + timedelta(days=1))
    env.cycle(tomorrow)
    done = env.intent(intent)
    assert (done["status"], done["filled_quantity"], done["error"]) == ("cancelled", 30, "day order expired with unfilled quantity")
    assert env.intent(sell)["status"] == "cancelled" and env.reconcile() == {"matched": 1}
    # 다음 날에는 한도가 새로 생긴다
    again = env.order("sell", 30)
    env.cycle(tomorrow)
    assert env.intent(again)["status"] == "filled" and env.state()["positions"] == []


def test_kill_switch(env):
    waiting = env.order()
    put = lambda engaged, actor: env.client.put(  # noqa: E731
        "/api/v1/kill-switch", json={"engaged": engaged, "actor": actor, "reason": "drill"})
    assert put(True, "risk").json()["engaged"] is True
    assert rejected(env.order(instrument_id="XKRX:000660")) == ["kill_switch"]
    env.cycle()  # 이미 접수된 주문도 전송하지 않는다
    assert env.intent(waiting)["status"] == "cancelled" and env.broker.get_order(waiting["id"]) is None
    assert put(False, "risk").status_code == 400
    assert put(False, "ceo").json()["engaged"] is False
    assert env.order()["status"] == "accepted"


def test_stale_accepted_order_is_not_sent(env):
    intent = env.order()
    env.cycle(accept_ttl_seconds=0)
    assert env.intent(intent)["error"] == "expired before submission" and env.broker.get_order(intent["id"]) is None


def test_reconciliation_mismatch_blocks_buys_until_fixed(env):
    from frontier_execution.storage.models import Position

    env.order()
    env.cycle()

    def set_quantity(value):
        with env.sessions() as session:
            session.get(Position, (uuid.UUID(env.account), SAMSUNG)).quantity = value
            session.commit()

    set_quantity(90)
    assert env.reconcile() == {"mismatch": 1}
    assert "ledger 90, broker 100" in env.state()["blocked_reason"]
    env.reconcile()
    from frontier_execution.storage.models import EventOutbox

    with env.sessions() as session:
        blocked = [e.payload for e in session.query(EventOutbox) if e.payload["type"] == "account_blocked"]
    assert len(blocked) == 1 and "ledger 90" in blocked[0]["payload"]["reason"]  # 다시 대조해도 한 번만 알린다
    assert rejected(env.order(instrument_id="XKRX:000660")) == ["account_blocked"]
    unblock = lambda actor: env.client.post(  # noqa: E731
        f"/api/v1/accounts/{env.account}/unblock", json={"actor": actor, "reason": "checked"})
    assert unblock("ceo").status_code == 409  # 아직 불일치
    set_quantity(100)
    assert unblock("risk").status_code == 400
    assert unblock("ceo").json()["blocked_reason"] is None


def test_slow_broker_does_not_block_order_intake(env):
    """대조·전송 중 증권사 응답을 기다리는 동안에도 같은 계좌의 주문을 접수할 수 있다."""
    from frontier_execution.brokers.sim import SimBroker
    from frontier_execution.orders.reconcile import reconcile_all

    placed = []

    class Slow(SimBroker):
        def _intake(self):
            # 계좌가 잠겨 있으면 이 요청이 끝나지 않는다
            with ThreadPoolExecutor(1) as pool:
                placed.append(pool.submit(env.order, instrument_id=f"XKRX:00000{len(placed)}", quantity=1).result(timeout=10))

        def balance(self, account_id):
            self._intake()
            return super().balance(account_id)

        def submit(self, order):
            super().submit(order)
            if len(placed) < 3:
                self._intake()

    broker = Slow(env.sessions, env.settings)
    reconcile_all(env.sessions, broker)
    env.cycle(broker)
    assert len(placed) >= 2 and all(p["status"] == "accepted" for p in placed)


def _publish(env, handler):
    import httpx

    from frontier_execution.events import publish_batch

    with env.sessions() as session, httpx.Client(base_url="http://core", transport=httpx.MockTransport(handler)) as client:
        return publish_batch(session, client)


def test_finished_orders_are_announced_once(env):
    import json

    import httpx

    seen = []

    def accept(request):
        seen.append(json.loads(request.content))
        return httpx.Response(202)

    order = env.order(client_ref="decision:x")
    assert _publish(env, accept) == {"sent": 0, "retry": 0, "failed": 0}  # 접수만으로는 알리지 않는다
    env.cycle()
    refused = env.order(quantity=600)
    assert _publish(env, accept)["sent"] == 2 and _publish(env, accept)["sent"] == 0
    filled, rejected_event = seen
    payload = filled["payload"]
    assert (payload["order_id"], payload["client_ref"], payload["status"]) == (order["id"], "decision:x", "filled")
    assert (payload["filled_quantity"], payload["avg_fill_price"]) == (100, "1000.5")
    assert rejected_event["payload"]["order_id"] == refused["id"]
    assert rejected_event["payload"]["violations"][0]["code"] == "max_order_amount"
    schema = json.loads((ROOT / "contracts/events/execution-event-v1.schema.json").read_text(encoding="utf-8"))
    for event in seen:
        assert set(event) == set(schema["required"]) == set(schema["properties"])
        assert event["type"] in schema["properties"]["type"]["enum"]


def test_event_delivery_failures(env):
    import httpx
    from sqlalchemy import text

    def respond(code):
        return _publish(env, lambda request: httpx.Response(code))

    def make_due():
        with env.sessions() as session:
            session.execute(text("UPDATE event_outbox SET next_attempt_at = now() - interval '1 second'"))
            session.commit()

    env.order(quantity=600)
    for code in (503, 401):
        assert respond(code)["retry"] == 1
        assert respond(202) == {"sent": 0, "retry": 0, "failed": 0}  # 대기 시간 전에는 다시 보내지 않는다
        make_due()
    assert respond(422)["failed"] == 1
    assert 'queue_items{queue="outbox",service="execution",status="failed"} 1.0' in env.client.get("/metrics").text


def test_audit_is_append_only(env):
    from sqlalchemy import text
    from sqlalchemy.exc import DBAPIError

    intent = env.order()
    env.cycle()
    events = [a["event"] for a in env.client.get("/api/v1/audit", params={"subject": intent["id"]}).json()]
    assert events == ["intent_filled", "fill_applied", "intent_submitted", "intent_submitting", "intent_accepted"]
    for sql in ("UPDATE audit_log SET actor = 'x'", "DELETE FROM audit_log"):
        with env.sessions() as session, pytest.raises(DBAPIError, match="append-only"):
            session.execute(text(sql))


def test_only_one_worker_is_active(env):
    from frontier_execution.db import get_engine
    from frontier_execution.worker import try_lock

    with get_engine().connect() as first, get_engine().connect() as second:
        assert try_lock(first) is True and try_lock(second) is False
        first.invalidate()  # 활성 worker의 연결이 끊기면 대기하던 쪽이 이어받는다
        for _ in range(50):
            if taken := try_lock(second):
                break
            threading.Event().wait(0.1)
        assert taken
        second.invalidate()


def test_validation_and_metrics(env):
    env.order(quantity=0, expect=422)
    env.order(instrument_id="../x", expect=422)
    env.order(account_id=str(uuid.uuid4()), expect=404)
    assert env.client.post("/api/v1/accounts", json={
        "name": "x", "mode": "live", "currency": "KRW", "initial_cash": "1"}).status_code == 422
    env.order()
    assert 'queue_items{queue="orders",service="execution",status="accepted"} 1.0' in env.client.get("/metrics").text


def test_total_loss_limit_counts_unrealized_loss(env, monkeypatch):
    env.policy = env.new_policy(max_total_loss="10000", max_volume_ratio="0.1")
    prices = {SAMSUNG: D(1000), "XKRX:000660": D(1000)}
    plain = env.market.quote

    def quote(instrument_id, include_synthetic):
        from dataclasses import replace

        price = prices[instrument_id]
        return replace(plain(instrument_id, include_synthetic), price=price, avg_volume=D(1000)) if price else None

    monkeypatch.setattr(env.market, "quote", quote)
    assert rejected(env.order(quantity=101)) == ["max_volume_ratio"]
    env.order(quantity=100)
    env.cycle()
    other = {"instrument_id": "XKRX:000660", "quantity": 1}
    prices[SAMSUNG] = D(901)  # 평가손실 9,900 + 비용 약 65
    assert env.order(**other)["status"] == "accepted"
    env.cycle()
    prices[SAMSUNG] = D(899)
    assert rejected(env.order(**other)) == ["max_total_loss"]
    prices[SAMSUNG] = None  # 보유 종목의 시세를 모르면 매수하지 않는다
    assert rejected(env.order(**other)) == ["valuation_unavailable"]
    prices[SAMSUNG] = D(899)
    assert env.order("sell", 100)["status"] == "accepted"
    assert env.client.get("/api/v1/risk-policies/active?currency=KRW").json()["max_total_loss"] == "10000"
