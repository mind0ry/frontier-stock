"""요청 스키마 검증과 상태 전이 규칙 단위 테스트 (DB 불필요)."""

import pytest
from pydantic import ValidationError

from frontier_memory.memories.schemas import MemoryCandidateCreate, SearchRequest, StatusChangeRequest
from frontier_memory.memories.service import InvalidTransition, check_transition, request_fingerprint

BASE = {
    "namespace": "employee:cio",
    "kind": "semantic",
    "content": "테스트 기억",
    "mode": "dev",
    "source": "unit-test",
    "observed_at": "2026-12-01T00:00:00Z",
}


def test_candidate_requires_timezone():
    with pytest.raises(ValidationError):
        MemoryCandidateCreate(**{**BASE, "observed_at": "2026-12-01T00:00:00"})


def test_candidate_rejects_bad_namespace_and_validity():
    with pytest.raises(ValidationError):
        MemoryCandidateCreate(**{**BASE, "namespace": "Employee CIO"})
    with pytest.raises(ValidationError):
        MemoryCandidateCreate(
            **{**BASE, "valid_from": "2026-12-02T00:00:00Z", "valid_until": "2026-12-01T00:00:00Z"}
        )


def test_fingerprint_stable_and_sensitive():
    a = MemoryCandidateCreate(**BASE)
    assert request_fingerprint(a) == request_fingerprint(MemoryCandidateCreate(**BASE))
    assert request_fingerprint(a) != request_fingerprint(MemoryCandidateCreate(**{**BASE, "content": "다름"}))


def test_verified_requires_evidence():
    with pytest.raises(ValidationError):
        StatusChangeRequest(status="verified", actor="risk-manager", reason="근거 확인")
    StatusChangeRequest(status="rejected", actor="risk-manager", reason="근거 부족")


def test_search_defaults_to_verified_only():
    assert SearchRequest(query="반도체", namespaces=["shared"]).statuses == ["verified"]


@pytest.mark.parametrize(
    ("src", "dst", "ok"),
    [
        ("candidate", "verified", True),
        ("candidate", "rejected", True),
        ("verified", "superseded", True),
        ("candidate", "superseded", False),
        ("rejected", "verified", False),
        ("verified", "rejected", False),
    ],
)
def test_transitions(src, dst, ok):
    if ok:
        check_transition(src, dst)
    else:
        with pytest.raises(InvalidTransition):
            check_transition(src, dst)
