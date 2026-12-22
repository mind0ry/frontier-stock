"""대화 API: 대화 생성·목록·조회, 메시지 전송(AI 직원 응답 생성, Idempotency-Key 지원), 메시지 목록."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Header, Query, Response, status

from frontier_core.api.deps import MemoryClientDep, ProviderDep, RequestIdDep, SessionDep, SettingsDep
from frontier_core.context.memory_context import fetch_memory_context
from frontier_core.conversations import service
from frontier_core.conversations.schemas import (
    ConversationCreate,
    ConversationOut,
    ExchangeOut,
    MessageCreate,
    MessageOut,
)
from frontier_core.errors import DomainError, to_http

router = APIRouter(prefix="/api/v1/conversations", tags=["conversations"])


@router.post("", response_model=ConversationOut, status_code=status.HTTP_201_CREATED)
async def create_conversation(body: ConversationCreate, session: SessionDep):
    try:
        return await service.create_conversation(session, body)
    except DomainError as exc:
        raise to_http(exc)


@router.get("", response_model=list[ConversationOut])
async def list_conversations(
    session: SessionDep,
    employee_id: str | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
):
    return await service.list_conversations(session, employee_id, limit)


@router.get("/{conversation_id}", response_model=ConversationOut)
async def get_conversation(conversation_id: uuid.UUID, session: SessionDep):
    try:
        return await service.get_conversation(session, conversation_id)
    except DomainError as exc:
        raise to_http(exc)


@router.get("/{conversation_id}/messages", response_model=list[MessageOut])
async def list_messages(
    conversation_id: uuid.UUID,
    session: SessionDep,
    after_seq: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
):
    try:
        return await service.list_messages(session, conversation_id, after_seq, limit)
    except DomainError as exc:
        raise to_http(exc)


@router.post("/{conversation_id}/messages", response_model=ExchangeOut, status_code=status.HTTP_201_CREATED)
async def post_message(
    conversation_id: uuid.UUID,
    body: MessageCreate,
    response: Response,
    session: SessionDep,
    settings: SettingsDep,
    provider: ProviderDep,
    memory_client: MemoryClientDep,
    request_id: RequestIdDep,
    idempotency_key: Annotated[str | None, Header(max_length=200)] = None,
):
    try:
        conversation = await service.get_conversation(session, conversation_id)
        memories, context_info = await fetch_memory_context(
            memory_client, conversation.employee_id, body.content, settings.memory_context_limit, request_id
        )
        ceo_message, reply, created = await service.post_message(
            session,
            provider,
            conversation_id,
            body.content,
            settings.context_recent_messages,
            idempotency_key=idempotency_key,
            trace_id=request_id,
            memories=memories,
            context_info=context_info,
        )
    except DomainError as exc:
        raise to_http(exc)
    if not created:
        response.status_code = status.HTTP_200_OK
    return ExchangeOut(ceo_message=MessageOut.model_validate(ceo_message), reply=MessageOut.model_validate(reply))
