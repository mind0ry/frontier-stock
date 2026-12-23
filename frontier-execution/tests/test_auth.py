"""내부 인증 테스트: 토큰 없음·틀림 401, 맞으면 통과, 헬스·지표 경로는 인증 없이 허용, 토큰 미설정 시 503."""

import pytest
from fastapi.testclient import TestClient

from frontier_execution.config import get_settings
from frontier_execution.main import app


@pytest.fixture
def auth_env(monkeypatch):
    def configure(token: str):
        monkeypatch.setenv("AUTH_DISABLED", "false")
        monkeypatch.setenv("API_TOKEN", token)
        get_settings.cache_clear()

    yield configure
    get_settings.cache_clear()


def test_token_required(auth_env):
    auth_env("s3cret")
    client = TestClient(app)
    assert client.get("/api/v1/status").status_code == 401
    assert client.get("/api/v1/status", headers={"Authorization": "Bearer wrong"}).status_code == 401
    assert client.get("/api/v1/status", headers={"Authorization": "Bearer s3cret"}).status_code == 200
    assert client.get("/health").status_code == 200
    assert client.get("/metrics").status_code == 200


def test_missing_token_config_fails_closed(auth_env):
    auth_env("")
    assert TestClient(app).get("/api/v1/status").status_code == 503
