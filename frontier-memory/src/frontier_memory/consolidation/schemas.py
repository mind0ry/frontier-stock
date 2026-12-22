"""기억 통합 API 스키마: 비슷한 기억 묶음(제안)과 병합 요청·응답."""

import uuid

from pydantic import BaseModel, Field, model_validator

from frontier_memory.memories.schemas import MemoryOut


class SimilarGroup(BaseModel):
    # 남길 것으로 제안하는 기억 (verified 우선, 그다음 가장 먼저 관측된 것)
    suggested_survivor_id: uuid.UUID
    memories: list[MemoryOut]


class SimilarGroupsOut(BaseModel):
    scanned: int
    groups: list[SimilarGroup]


class MergeRequest(BaseModel):
    survivor_id: uuid.UUID
    duplicate_ids: list[uuid.UUID] = Field(min_length=1, max_length=100)
    actor: str = Field(min_length=1, max_length=200)
    reason: str = Field(min_length=1, max_length=2000)

    @model_validator(mode="after")
    def _distinct(self):
        if self.survivor_id in self.duplicate_ids:
            raise ValueError("survivor_id must not be in duplicate_ids")
        if len(set(self.duplicate_ids)) != len(self.duplicate_ids):
            raise ValueError("duplicate_ids must be unique")
        return self


class MergeOut(BaseModel):
    survivor: MemoryOut
    superseded: list[uuid.UUID]
    rejected: list[uuid.UUID]
