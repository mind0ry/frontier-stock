"""제어 API 통합 테스트: 알림 설정 저장, 일정 켜고 끄기, 정해 둔 작업만 실행, 계좌 만들기, 출금 예정·입출금, 제어 기록 (실제 PostgreSQL 필요)."""

import json

import httpx
import pytest

from frontier_core.clients.analytics import AnalyticsClient
from frontier_core.main import app

ACCOUNT = "00000000-0000-0000-0000-0000000000a1"


class Analytics:
    """받은 요청을 모으고 정해진 답을 하는 가짜 analytics."""

    def __init__(self):
        self.calls = []
        self.schedules = [{"id": "market-bars", "kind": "ingest_market_bars", "params": {"provider": "data_go_kr"}, "weekdays": [0, 1, 2, 3, 4],
                           "local_time": "14:00", "timezone": "Asia/Seoul", "calendar": "XKRX", "repeat_minutes": None, "until_time": None,
                           "enabled": False, "next_run_at": None, "last_run_at": None}]

    def handle(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content) if request.content else None
        self.calls.append((request.method, request.url.path, body, request.headers.get("idempotency-key")))
        path = request.url.path
        if path == "/api/v1/job-schedules":
            return httpx.Response(200, json=self.schedules)
        if path.startswith("/api/v1/job-schedules/"):
            return httpx.Response(200, json={**body, "id": path.rsplit("/", 1)[1]})
        if path == "/api/v1/jobs":
            return httpx.Response(202, json={"id": "job-1", "kind": body["kind"], "status": "queued"})
        if path == "/api/v1/paper/accounts":
            return httpx.Response(409 if body["name"] == "있는 이름" else 201, json={"id": ACCOUNT, **body})
        if path.endswith("/allocation"):
            return httpx.Response(400 if body["weights"].get("day_trade", 0) > 30 else 200, json={"id": ACCOUNT, "allocation": []})
        if path.endswith("/reserve"):
            return httpx.Response(400 if body["amount"] == "999" else 200, json={"account": {"id": ACCOUNT, "reserved_cash": body["amount"]}, "orders": []})
        if path.endswith(("/withdrawals", "/deposits")):
            return httpx.Response(201, json={"kind": path.rsplit("/", 1)[1], "amount": body["amount"]})
        return httpx.Response(404)


@pytest.fixture
def analytics(client):
    fake = Analytics()
    app.state.analytics_client = AnalyticsClient("http://analytics", transport=httpx.MockTransport(fake.handle))
    return fake


def test_notification_settings_are_saved_and_validated(client):
    first = client.get("/api/v1/control/notifications").json()
    assert first["muted"] == [] and first["daily_report"] and "news" in first["alerts"]
    saved = client.put("/api/v1/control/notifications", json={"muted": ["news", "jobs", "news"], "daily_report": False})
    assert saved.status_code == 200 and saved.json()["muted"] == ["jobs", "news"] and saved.json()["weekly_report"] is True
    assert client.get("/api/v1/control/notifications").json()["daily_report"] is False
    assert client.put("/api/v1/control/notifications", json={"muted": ["없는 종류"]}).status_code == 422
    assert client.put("/api/v1/control/notifications", json={"muted": [], "telegram_token": "x"}).status_code == 422
    log = client.get("/api/v1/control/log").json()
    assert [(e["action"], e["actor"]) for e in log] == [("notifications", "service")] and log[0]["detail"]["muted"] == ["jobs", "news"]


def test_schedule_is_only_switched_on_or_off(client, analytics):
    done = client.post("/api/v1/control/schedules/market-bars", json={"enabled": True})
    assert done.status_code == 200 and done.json()["enabled"] is True
    method, path, body, _ = analytics.calls[-1]
    # 시각과 하는 일은 그대로 두고 켜짐만 바꾼다
    assert (method, path) == ("PUT", "/api/v1/job-schedules/market-bars")
    assert body == {"kind": "ingest_market_bars", "params": {"provider": "data_go_kr"}, "weekdays": [0, 1, 2, 3, 4], "local_time": "14:00",
                    "timezone": "Asia/Seoul", "calendar": "XKRX", "repeat_minutes": None, "until_time": None, "enabled": True}
    assert client.post("/api/v1/control/schedules/none", json={"enabled": True}).status_code == 404
    assert client.post("/api/v1/control/schedules/market-bars", json={"enabled": True, "local_time": "03:00"}).json()["local_time"] == "14:00"


def test_only_listed_jobs_run_with_fixed_inputs(client, analytics):
    done = client.post("/api/v1/control/jobs", json={"name": "pick_backtest"})
    assert done.status_code == 202 and done.json()["id"] == "job-1"
    method, path, body, key = analytics.calls[-1]
    assert (method, path, body) == ("POST", "/api/v1/jobs", {"kind": "pick_backtest", "params": {"split_date": "2024-02-29"}})
    assert key.startswith("control:pick_backtest:")
    # 목록에 없는 작업이나 직접 넣은 입력은 받지 않는다
    for bad in ({"name": "replay"}, {"name": "run_strategy"}, {"kind": "pick_backtest"}):
        assert client.post("/api/v1/control/jobs", json=bad).status_code == 422
    assert set(client.get("/api/v1/control/options").json()["jobs"]) == {
        "market_bars", "disclosures", "listed_shares", "pattern_study", "pick_backtest", "issue_playbook", "minute_bars", "day_trade_backtest"}


def test_account_and_cash_controls(client, analytics):
    made = client.post("/api/v1/control/accounts", json={"name": "전 종목 쉬기", "initial_cash": "5000000", "preset": "rest_in_downtrend", "size": 10})
    assert made.status_code == 201
    assert analytics.calls[-1][2] == {"name": "전 종목 쉬기", "currency": "KRW", "initial_cash": "5000000", "strategy": "market_pick",
                                      "strategy_params": {"size": 10, "cash_in_downtrend": True}, "comparison_group": "quant"}
    # 단타 계좌는 위험 한도를 화면에서 정하지 않는다 (analytics의 기본 한도를 쓴다)
    assert client.post("/api/v1/control/accounts", json={"name": "단타", "initial_cash": "3000000", "preset": "day_trade"}).status_code == 201
    assert analytics.calls[-1][2] == {"name": "단타", "currency": "KRW", "initial_cash": "3000000", "strategy": "day_trade",
                                      "strategy_params": {}, "comparison_group": "quant"}
    assert client.post("/api/v1/control/accounts", json={"name": "있는 이름", "initial_cash": "1"}).status_code == 400
    assert client.post("/api/v1/control/accounts", json={"name": "x", "initial_cash": "1", "preset": "all_in"}).status_code == 422

    base = f"/api/v1/control/accounts/{ACCOUNT}"
    assert client.post(f"{base}/reserve", json={"amount": "500000"}).json()["account"]["reserved_cash"] == "500000"
    assert client.post(f"{base}/reserve", json={"amount": "999"}).status_code == 400
    assert client.post(f"{base}/withdrawals", json={}).json()["kind"] == "withdrawals" and analytics.calls[-1][2]["amount"] is None
    assert client.post(f"{base}/deposits", json={"amount": "300000"}).json()["amount"] == "300000" and analytics.calls[-1][3].startswith("control:")
    assert client.post(f"{base}/deposits", json={}).status_code == 400
    assert client.post(f"{base}/orders", json={"amount": "1"}).status_code == 422
    actions = [e["action"] for e in client.get("/api/v1/control/log").json()]
    assert actions == ["deposits", "withdrawals", "reserve", "account", "account"]


def test_one_account_split_between_methods(client, analytics):
    made = client.post("/api/v1/control/accounts", json={"name": "내 계좌", "initial_cash": "10000000", "preset": "mix",
                                                         "weights": {"issue": 50, "market_pick": 30, "day_trade": 10}})
    assert made.status_code == 201
    assert analytics.calls[-1][2]["strategy"] == "mix"
    assert analytics.calls[-1][2]["strategy_params"] == {"weights": {"issue": 50, "market_pick": 30, "day_trade": 10}}

    url = f"/api/v1/control/accounts/{ACCOUNT}/allocation"
    assert client.post(url, json={"weights": {"issue": 60, "market_pick": 20, "day_trade": 5}}).status_code == 200
    assert analytics.calls[-1][:3] == ("PUT", f"/api/v1/paper/accounts/{ACCOUNT}/allocation", {"weights": {"issue": 60, "market_pick": 20, "day_trade": 5}})
    assert client.post(url, json={"weights": {"day_trade": 40}}).status_code == 400
    for bad in ({"weights": {"issue": 120}}, {"weights": {"index": 10}}, {"weights": {"bitcoin": 5}}, {"weights": {"issue": 10}, "day_trade": {"risk_per_trade": 1}}):
        assert client.post(url, json=bad).status_code == 422
    latest = client.get("/api/v1/control/log").json()[0]
    assert latest["action"] == "allocation" and latest["detail"]["weights"]["issue"] == 60
