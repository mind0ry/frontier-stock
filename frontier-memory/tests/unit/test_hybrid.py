"""RRF 결합 단위 테스트: 양쪽 순위에 모두 있는 항목이 위로 오고, 순위 정보가 보존되는지 확인."""

from frontier_memory.retrieval.hybrid import rrf_fuse


def test_item_in_both_rankings_ranks_first():
    fused = rrf_fuse([["a", "b", "c"], ["c", "a"]])
    assert [item for item, _, _ in fused][:2] == ["a", "c"]


def test_ranks_are_one_based_and_none_when_missing():
    fused = {item: ranks for item, _, ranks in rrf_fuse([["a", "b"], ["b"]])}
    assert fused["a"] == [1, None]
    assert fused["b"] == [2, 1]


def test_empty_rankings():
    assert rrf_fuse([[], []]) == []
