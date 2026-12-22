"""통계 유의성(PSR·DSR)과 대기열 지표 단위 테스트."""

import random

from fastapi import FastAPI
from fastapi.testclient import TestClient

from frontier_analytics.evaluation.significance import daily_sharpe, expected_max_sharpe, probabilistic_sharpe
from frontier_analytics.observability import install, set_queue


def test_probabilistic_sharpe():
    rng = random.Random(1)
    noise = [rng.gauss(0, 0.01) for _ in range(500)]
    mean = sum(noise) / len(noise)
    centered = [x - mean for x in noise]
    good = [x + 0.002 for x in centered]
    assert probabilistic_sharpe(good) > 0.99
    assert abs(probabilistic_sharpe([x + 1e-9 for x in centered]) - 0.5) < 0.01
    assert probabilistic_sharpe(good, benchmark=daily_sharpe(good)) == 0.5
    assert probabilistic_sharpe([0.0] * 100) is None and probabilistic_sharpe(good[:10]) is None


def test_more_trials_raise_the_bar():
    few, many = [0.0, 0.1], [0.0, 0.1] * 25
    assert expected_max_sharpe([0.1]) == 0.0
    assert 0 < expected_max_sharpe(few) < expected_max_sharpe(many)


def test_metrics_report_queue_and_database_failure():
    state = {"fail": False}

    def collect():
        if state["fail"]:
            raise RuntimeError("db down")
        set_queue("jobs", {"queued": 2}, 30.0)

    app = FastAPI()
    install(app, collect)
    client = TestClient(app)
    body = client.get("/metrics").text
    assert 'queue_items{queue="jobs",service="analytics",status="queued"} 2.0' in body
    assert 'queue_oldest_due_seconds{queue="jobs",service="analytics"} 30.0' in body and 'database_up{service="analytics"} 1.0' in body
    state["fail"] = True
    assert 'database_up{service="analytics"} 0.0' in client.get("/metrics").text
