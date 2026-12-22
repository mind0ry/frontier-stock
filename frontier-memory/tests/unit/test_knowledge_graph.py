"""지식 그래프 단위 테스트: 관계 규칙(자기 연결·유효기간·confirmed 근거 필수), 너비 우선 탐색 깊이·방향 무관·순환 처리."""

import uuid
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from frontier_memory.knowledge_graph.schemas import EdgeCreate
from frontier_memory.knowledge_graph.service import bfs


def test_edge_rules():
    a, b = uuid.uuid4(), uuid.uuid4()
    EdgeCreate(src_id=a, dst_id=b, relation="supplies", source="s")
    with pytest.raises(ValidationError):
        EdgeCreate(src_id=a, dst_id=a, relation="supplies", source="s")
    with pytest.raises(ValidationError):
        EdgeCreate(src_id=a, dst_id=b, relation="supplies", source="s", status="confirmed")
    with pytest.raises(ValidationError):
        EdgeCreate(src_id=a, dst_id=b, relation="supplies", source="s",
                   valid_from="2026-01-02T00:00:00Z", valid_until="2026-01-01T00:00:00Z")


def test_bfs_depth_direction_and_cycles():
    a, b, c, d = (uuid.uuid4() for _ in range(4))
    edges = [SimpleNamespace(id=1, src_id=a, dst_id=b), SimpleNamespace(id=2, src_id=c, dst_id=b),
             SimpleNamespace(id=3, src_id=c, dst_id=d), SimpleNamespace(id=4, src_id=d, dst_id=a)]

    def touching(ids):
        return [e for e in edges if e.src_id in ids or e.dst_id in ids]

    nodes1, found1 = bfs(touching, a, 1)
    assert nodes1 == {a, b, d} and set(found1) == {1, 4}
    nodes2, found2 = bfs(touching, a, 2)
    assert nodes2 == {a, b, c, d} and set(found2) == {1, 2, 3, 4}
