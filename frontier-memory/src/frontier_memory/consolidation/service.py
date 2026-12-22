"""기억 통합 로직: 임베딩이 비슷한 기억을 묶어 제안하고, 요청받은 병합만 수행한다.

자동 병합은 하지 않는다. 임베딩이 비슷해도 숫자나 부정 표현이 다르면 다른 사실일 수 있기 때문이다.
종류·실행 모드·임베딩 모델이 같은 기억끼리만 비교한다(개발·재현 기억이 실제 지식과 섞이지 않게).
병합은 원문을 지우지 않고 중복 기억의 상태만 바꾼다: verified → superseded, candidate → rejected.
"""

import uuid
from collections import defaultdict
from collections.abc import Sequence

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from frontier_memory.consolidation.schemas import MergeRequest
from frontier_memory.memories.models import Memory, MemoryStatusChange
from frontier_memory.memories.service import MemoryNotFound


class MergeConflict(Exception):
    pass


def similar_indexes(vectors: Sequence[Sequence[float]], threshold: float) -> list[list[int]]:
    """코사인 유사도가 threshold 이상인 것끼리 연결해 2개 이상인 묶음의 인덱스를 돌려준다."""
    if len(vectors) < 2:
        return []
    matrix = np.asarray(vectors, dtype=np.float64)
    norms = np.linalg.norm(matrix, axis=1, keepdims=True)
    unit = np.divide(matrix, norms, out=np.zeros_like(matrix), where=norms > 0)
    parent = list(range(len(vectors)))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for i, j in np.argwhere(np.triu(unit @ unit.T >= threshold, k=1)):
        parent[find(int(j))] = find(int(i))
    groups: dict[int, list[int]] = defaultdict(list)
    for i in range(len(vectors)):
        groups[find(i)].append(i)
    return [g for g in groups.values() if len(g) > 1]


def suggest(session: Session, namespace: str, threshold: float, limit: int) -> tuple[int, list[list[Memory]]]:
    """최근 기억 limit개 안에서 비슷한 묶음을 찾는다. 묶음의 첫 번째가 남길 것으로 제안하는 기억이다."""
    memories = session.scalars(
        select(Memory)
        .where(Memory.namespace == namespace, Memory.status.in_(["candidate", "verified"]), Memory.embedding.is_not(None))
        .order_by(Memory.created_at.desc(), Memory.id)
        .limit(limit)
    ).all()
    buckets: dict[tuple, list[Memory]] = defaultdict(list)
    for memory in memories:
        buckets[(memory.kind, memory.mode, memory.embedding_model)].append(memory)
    groups = [
        sorted((bucket[i] for i in indexes), key=lambda m: (m.status != "verified", m.observed_at, str(m.id)))
        for bucket in buckets.values()
        for indexes in similar_indexes([m.embedding for m in bucket], threshold)
    ]
    return len(memories), groups


def merge(session: Session, req: MergeRequest) -> tuple[Memory, list[uuid.UUID], list[uuid.UUID]]:
    """반환: (남긴 기억, superseded로 바꾼 id, rejected로 바꾼 id). 하나라도 조건에 맞지 않으면 아무것도 바꾸지 않는다."""
    ids = [req.survivor_id, *req.duplicate_ids]
    # 교착을 피하려고 항상 같은 순서로 잠근다.
    rows = session.scalars(select(Memory).where(Memory.id.in_(ids)).order_by(Memory.id).with_for_update()).all()
    by_id = {m.id: m for m in rows}
    if missing := [i for i in ids if i not in by_id]:
        raise MemoryNotFound(missing[0])
    survivor = by_id[req.survivor_id]
    if survivor.status != "verified":
        raise MergeConflict(f"survivor must be verified (is {survivor.status})")
    duplicates = [by_id[i] for i in req.duplicate_ids]
    for memory in duplicates:
        if (memory.namespace, memory.kind, memory.mode) != (survivor.namespace, survivor.kind, survivor.mode):
            raise MergeConflict(f"memory {memory.id} differs in namespace, kind or mode")
        if memory.status not in ("candidate", "verified"):
            raise MergeConflict(f"memory {memory.id} is already {memory.status}")
    changed: dict[str, list[uuid.UUID]] = {"superseded": [], "rejected": []}
    for memory in duplicates:
        to_status = "superseded" if memory.status == "verified" else "rejected"
        session.add(MemoryStatusChange(
            memory_id=memory.id, from_status=memory.status, to_status=to_status, actor=req.actor, reason=req.reason,
            evidence=[{"type": "merged_into", "memory_id": str(survivor.id)}],
        ))
        memory.status = to_status
        changed[to_status].append(memory.id)
    session.commit()
    return survivor, changed["superseded"], changed["rejected"]
