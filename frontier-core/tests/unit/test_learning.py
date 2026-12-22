"""학습 루프 단위 테스트: 업무 결과 → 기억 후보 변환(namespace·mode·길이 제한·출처), memory 계약 필수 필드 충족, 재시도 대기."""

import json
import pathlib
import uuid
from datetime import datetime, timedelta, timezone

from frontier_core.academy.learning import MAX_CONTENT, backoff, task_result_candidate
from frontier_core.tasks.models import Task

MEMORY_CONTRACT = pathlib.Path(__file__).resolve().parents[3] / "frontier-memory" / "contracts" / "openapi-v1.json"


def _task():
    return Task(id=uuid.uuid4(), employee_id="market-analyst", kind="analysis", title="이벤트 분석",
                instruction="분석하라", origin="event", origin_ref="evt-1", run_mode="normal")


def test_candidate_shape_and_dev_mode_for_mock():
    task = _task()
    now = datetime(2026, 12, 22, tzinfo=timezone.utc)
    body = task_result_candidate(task, "결과", "mock", now)
    assert body["namespace"] == "employee:market-analyst"
    assert body["mode"] == "dev" and body["kind"] == "episodic"
    assert body["source_ref"] == f"task:{task.id}" and body["observed_at"] == now.isoformat()
    assert task_result_candidate(task, "결과", "anthropic", now)["mode"] == "general"
    task.run_mode = "replay"
    assert task_result_candidate(task, "결과", "anthropic", now)["mode"] == "replay"
    assert task_result_candidate(task, "결과", "mock", now)["mode"] == "dev"
    assert len(task_result_candidate(task, "가" * 30000, "mock", now)["content"]) == MAX_CONTENT


def test_candidate_satisfies_memory_contract():
    if not MEMORY_CONTRACT.exists():
        return
    schema = json.loads(MEMORY_CONTRACT.read_text(encoding="utf-8"))["components"]["schemas"]["MemoryCandidateCreate"]
    body = task_result_candidate(_task(), "결과", "mock", datetime.now(timezone.utc))
    assert set(schema["required"]) <= set(body)
    assert set(body) <= set(schema["properties"])


def test_backoff():
    assert backoff(1) == timedelta(seconds=5) and backoff(50) == timedelta(seconds=1800)
