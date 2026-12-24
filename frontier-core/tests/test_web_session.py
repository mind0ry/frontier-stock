"""CEO 화면 테스트: 로그인 쿠키(만료·위조·비밀번호 변경), 조회 전용 제한, analytics 조회 대행, 서비스가 멈췄을 때의 상태 응답."""

import httpx
import pytest
from fastapi.testclient import TestClient

from frontier_core import session
from frontier_core.api import market
from frontier_core.api import session as session_api
from frontier_core.clients.analytics import AnalyticsClient
from frontier_core.clients.memory import MemoryClient
from frontier_core.config import Settings, get_settings
from frontier_core.main import app

PASSWORD = "a-long-enough-password"


@pytest.fixture
def client(monkeypatch):
    async def no_wait(_):
        return None

    for key, value in {"AUTH_DISABLED": "false", "API_TOKEN": "tok", "CEO_PASSWORD": PASSWORD}.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setattr(session_api.asyncio, "sleep", no_wait)
    get_settings.cache_clear()
    yield TestClient(app)
    get_settings.cache_clear()


def _login(client, password=PASSWORD):
    return client.post("/api/v1/session", json={"password": password})


def test_login_gives_read_only_access(client):
    assert client.get("/api/v1/session").status_code == 401
    assert _login(client, "wrong").status_code == 401 and not client.cookies
    response = _login(client)
    cookie = response.headers["set-cookie"].lower()
    assert response.status_code == 200 and "httponly" in cookie and "samesite=strict" in cookie
    assert PASSWORD not in cookie
    assert client.get("/api/v1/status").status_code == 200
    for method, path in (("POST", "/api/v1/decisions"), ("POST", "/api/v1/policies"), ("PATCH", "/api/v1/schedules/x"),
                         # 출금 예정 금액은 화면 로그인으로 바꿀 수 없다 (Telegram 봇만)
                         ("POST", "/api/v1/market/paper-accounts/00000000-0000-0000-0000-000000000001/reserve"),
                         ("POST", "/api/v1/market/paper-accounts/00000000-0000-0000-0000-000000000001/withdrawals"),
                         ("POST", "/api/v1/market/paper-accounts/00000000-0000-0000-0000-000000000001/deposits")):
        assert client.request(method, path, json={}).status_code == 403
    # 잘못된 토큰을 함께 보내면 쿠키로 대신 통과시키지 않는다
    assert client.get("/api/v1/status", headers={"Authorization": "Bearer bad"}).status_code == 401
    assert client.delete("/api/v1/session").status_code == 204
    assert client.get("/api/v1/session").status_code == 401


def test_cookie_expiry_tampering_and_rotation():
    settings = Settings(api_token="tok", ceo_password=PASSWORD)
    cookie = session.issue(settings, now=1000)
    assert session.is_valid(cookie, settings, now=1000 + 11 * 3600)
    assert not session.is_valid(cookie, settings, now=1000 + 12 * 3600)
    expires, signature = cookie.split(".")
    for bad in (None, "", "x", f"{int(expires) + 1}.{signature}", f"{expires}.", "한글.한글"):
        assert not session.is_valid(bad, settings, now=1000)
    assert not session.is_valid(cookie, Settings(api_token="tok", ceo_password=PASSWORD + "2"), now=1000)
    assert not session.is_valid(cookie, Settings(api_token="tok2", ceo_password=PASSWORD), now=1000)


def test_short_or_missing_password_disables_login(client, monkeypatch):
    monkeypatch.setenv("CEO_PASSWORD", "short")
    get_settings.cache_clear()
    assert _login(client, "short").status_code == 503


def test_market_proxy_and_system_status(client, monkeypatch):
    seen = []

    def analytics(request):
        seen.append(request)
        if request.url.path.endswith("/equity"):
            return httpx.Response(404)
        if request.url.path == "/ready":
            return httpx.Response(200)
        return httpx.Response(500) if "jobs" in request.url.path else httpx.Response(200, json=[{"id": "a"}])

    def memory(_):
        raise httpx.ConnectError("down")

    async def broken():
        raise RuntimeError("db down")

    monkeypatch.setattr(market, "_task_counts", broken)
    app.state.analytics_client = AnalyticsClient("http://analytics", transport=httpx.MockTransport(analytics), token="up")
    app.state.memory_client = MemoryClient("http://memory", transport=httpx.MockTransport(memory))
    _login(client)
    assert client.get("/api/v1/market/news?limit=5").json() == [{"id": "a"}]
    assert seen[0].url.params["limit"] == "5" and seen[0].url.params["include_synthetic"] == "true"
    assert seen[0].headers["authorization"] == "Bearer up" and "cookie" not in seen[0].headers
    account = "00000000-0000-0000-0000-000000000001"
    assert client.get(f"/api/v1/market/paper-accounts/{account}/equity").status_code == 404
    assert client.get("/api/v1/market/paper-accounts/..%2F..%2Fx/orders").status_code in (404, 422)
    assert client.get("/api/v1/market/jobs").status_code == 502
    system = client.get("/api/v1/system").json()
    assert system["services"] == {"core": False, "analytics": True, "memory": False} and system["tasks"] == {}
    assert system["live_trading"] is False


def test_login_may_change_only_through_the_control_api_with_its_header(client):
    _login(client)
    header = {"X-Frontier-Control": "1"}
    # 제어 경로라도 헤더가 없으면 막는다 (다른 사이트의 페이지가 보낸 요청)
    assert client.put("/api/v1/control/notifications", json={"muted": []}).status_code == 403
    # 헤더가 있어도 제어 경로가 아니면 막는다
    for method, path in (("POST", "/api/v1/decisions"), ("POST", "/api/v1/policies"), ("POST", "/api/v1/tasks"),
                         ("POST", "/api/v1/market/paper-accounts/00000000-0000-0000-0000-000000000001/reserve")):
        assert client.request(method, path, json={}, headers=header).status_code == 403
    # 제어 경로 + 헤더는 인증을 통과한다 (여기서는 입력이 잘못돼 422)
    assert client.put("/api/v1/control/notifications", json={"muted": ["없는 종류"]}, headers=header).status_code == 422
    assert client.post("/api/v1/control/jobs", json={"name": "replay"}, headers=header).status_code == 422
