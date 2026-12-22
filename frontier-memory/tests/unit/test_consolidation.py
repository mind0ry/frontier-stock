"""기억 통합 단위 테스트: 유사 묶음 계산(연결·임계값·영벡터), 병합 요청 검증."""

import uuid

import pytest
from pydantic import ValidationError

from frontier_memory.consolidation.schemas import MergeRequest
from frontier_memory.consolidation.service import similar_indexes


def test_similar_indexes():
    vectors = [[1, 0], [2, 0.01], [0, 1], [0, 0], [0, 0], [0.01, 3]]
    assert sorted(map(sorted, similar_indexes(vectors, 0.99))) == [[0, 1], [2, 5]]
    assert similar_indexes(vectors[:1], 0.5) == [] and similar_indexes([], 0.5) == []


def test_merge_request_validation():
    a, b = uuid.uuid4(), uuid.uuid4()
    MergeRequest(survivor_id=a, duplicate_ids=[b], actor="ceo", reason="중복")
    for ids in ([a], [b, b], []):
        with pytest.raises(ValidationError):
            MergeRequest(survivor_id=a, duplicate_ids=ids, actor="ceo", reason="중복")
