"""analytics 기본 API 테스트: /health 응답, 실거래 비활성 상태, 요청 ID 전파, /metrics 지표 노출 확인."""

from fastapi.testclient import TestClient
from frontier_analytics.main import app
client = TestClient(app)
def test_health():
    assert client.get('/health').json() == {'service':'analytics','status':'ok'}
def test_live_disabled():
    assert client.get('/api/v1/status').json()['live_trading'] is False
def test_request_id_echoed_and_metrics():
    res = client.get('/api/v1/status', headers={'X-Request-ID': 'test-rid'})
    assert res.headers['x-request-id'] == 'test-rid'
    body = client.get('/metrics').text
    assert 'http_requests_total{method="GET",path="/api/v1/status",service="analytics",status="200"}' in body
