"""장기 작업 큐 단위 테스트 (DB 없음): 종류·스키마 등록, 입력 검증(422), 재시도 대기, worker의 성공·실패 분류, 임대 연장."""

import threading
import time
import uuid
from contextlib import nullcontext
from types import SimpleNamespace
from typing import get_args

import pytest
from fastapi.testclient import TestClient
from pydantic import BaseModel

from frontier_analytics import job_worker
from frontier_analytics.api.schemas import JobKindName
from frontier_analytics.config import Settings
from frontier_analytics.db import get_session
from frontier_analytics.errors import NotFound, UpstreamError
from frontier_analytics.jobs.handlers import JOB_KINDS, JobKind
from frontier_analytics.jobs.service import backoff, request_hash
from frontier_analytics.main import app


def test_kinds_match_api_contract_and_replay_is_not_retried():
    assert set(get_args(JobKindName)) == set(JOB_KINDS)
    assert JOB_KINDS["replay"].max_attempts == 1


def test_backoff_and_request_hash():
    assert [backoff(n).total_seconds() for n in (1, 2, 3, 20)] == [10, 20, 40, 600]
    assert request_hash("a", {"x": 1, "y": 2}) == request_hash("a", {"y": 2, "x": 1}) != request_hash("b", {"x": 1, "y": 2})


@pytest.fixture
def client():
    app.dependency_overrides[get_session] = lambda: None
    yield TestClient(app)
    app.dependency_overrides.pop(get_session)


def test_invalid_params_return_422_with_location(client):
    res = client.post("/api/v1/jobs", json={"kind": "run_strategy", "params": {}})
    assert res.status_code == 422 and res.json()["detail"][0]["loc"] == ["body", "params", "account_id"]
    # 모델 검증기(ValueError)에서 난 오류도 직렬화된다
    bad = {"provider": "fixture", "instrument_ids": ["A"], "start": "2025-02-01", "end": "2025-01-01"}
    assert client.post("/api/v1/jobs", json={"kind": "ingest_daily_bars", "params": bad}).status_code == 422
    assert client.post("/api/v1/jobs", json={"kind": "live_order", "params": {}}).status_code == 422


class _Empty(BaseModel):
    pass


def _run(monkeypatch, handler):
    job = SimpleNamespace(id=uuid.uuid4(), kind="t", params={}, attempts=1, max_attempts=3, lease_token=uuid.uuid4())
    saved = {}
    monkeypatch.setitem(JOB_KINDS, "t", JobKind(_Empty, handler))
    monkeypatch.setattr(job_worker.service, "claim", lambda session, lease: job)
    monkeypatch.setattr(job_worker.service, "finish", lambda s, i, t, **kw: saved.update(kw) or "done")
    assert job_worker.run_once(lambda: nullcontext(None), Settings()) is True
    return saved


def test_worker_classifies_outcomes(monkeypatch):
    def fail(exc):
        def handler(*_):
            raise exc
        return handler

    assert _run(monkeypatch, lambda *_: {"id": "1"}) == {"result": {"id": "1"}, "error": None, "retryable": False}
    permanent = _run(monkeypatch, fail(NotFound("없음")))
    assert permanent["error"] == "not_found: 없음" and permanent["retryable"] is False
    assert _run(monkeypatch, fail(UpstreamError("장애")))["retryable"] is True
    assert _run(monkeypatch, fail(RuntimeError("x")))["retryable"] is True


def test_worker_idle_when_queue_empty(monkeypatch):
    monkeypatch.setattr(job_worker.service, "claim", lambda session, lease: None)
    assert job_worker.run_once(lambda: nullcontext(None), Settings()) is False


def test_heartbeat_extends_lease_then_stops(monkeypatch):
    beats, two = [], threading.Event()

    def extend(*_):
        beats.append(1)
        if len(beats) >= 2:
            two.set()
        return True

    monkeypatch.setattr(job_worker.service, "extend_lease", extend)
    with job_worker._heartbeat(lambda: nullcontext(None), uuid.uuid4(), uuid.uuid4(), 0.03):
        assert two.wait(5)
    count = len(beats)
    time.sleep(0.05)
    assert len(beats) == count
