"""Reciprocal Rank Fusion(RRF)으로 여러 검색 순위를 하나로 결합."""

from collections.abc import Hashable, Sequence

RRF_K = 60


def rrf_fuse(
    rankings: Sequence[Sequence[Hashable]], k: int = RRF_K
) -> list[tuple[Hashable, float, list[int | None]]]:
    """Reciprocal Rank Fusion. 반환: (id, 점수, 랭킹별 1-based 순위 또는 None), 점수 내림차순."""
    scores: dict[Hashable, float] = {}
    ranks: dict[Hashable, list[int | None]] = {}
    for i, ranking in enumerate(rankings):
        for pos, item in enumerate(ranking, start=1):
            scores[item] = scores.get(item, 0.0) + 1.0 / (k + pos)
            ranks.setdefault(item, [None] * len(rankings))[i] = pos
    ordered = sorted(scores, key=lambda item: (-scores[item], str(item)))
    return [(item, scores[item], ranks[item]) for item in ordered]
