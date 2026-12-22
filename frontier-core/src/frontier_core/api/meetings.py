"""회의 API: 회의 실행(`POST /api/v1/meetings`, 동기 실행), 목록, 단건(발언 포함)."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Query, status

from frontier_core.api.deps import ProviderDep, RequestIdDep, SessionDep
from frontier_core.errors import DomainError, to_http
from frontier_core.meetings import service
from frontier_core.meetings.schemas import MeetingCreate, MeetingMessageOut, MeetingOut

router = APIRouter(prefix="/api/v1/meetings", tags=["meetings"])


async def _out(session, meeting_id) -> MeetingOut:
    meeting, messages = await service.get_meeting(session, meeting_id)
    out = MeetingOut.model_validate(meeting)
    out.messages = [MeetingMessageOut.model_validate(m) for m in messages]
    return out


@router.post("", response_model=MeetingOut, status_code=status.HTTP_201_CREATED)
async def create_meeting(body: MeetingCreate, session: SessionDep, provider: ProviderDep, request_id: RequestIdDep):
    try:
        meeting = await service.run_meeting(session, provider, body, request_id)
        return await _out(session, meeting.id)
    except DomainError as exc:
        raise to_http(exc)


@router.get("", response_model=list[MeetingOut])
async def list_meetings(session: SessionDep, limit: Annotated[int, Query(ge=1, le=200)] = 50):
    return await service.list_meetings(session, limit)


@router.get("/{meeting_id}", response_model=MeetingOut)
async def get_meeting(meeting_id: uuid.UUID, session: SessionDep):
    try:
        return await _out(session, meeting_id)
    except DomainError as exc:
        raise to_http(exc)
