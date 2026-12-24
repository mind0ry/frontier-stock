"""대화 로직: 대화 생성·조회, CEO 메시지 저장 → 컨텍스트 조합 → AI 응답 생성·저장, 멱등 재시도 처리.

흐름: CEO 메시지를 먼저 커밋한 뒤 AI를 호출한다(긴 AI 호출 동안 DB 잠금을 잡지 않기 위함).
AI 호출이 실패하면 CEO 메시지만 남고, 같은 Idempotency-Key로 재시도하면 응답만 다시 생성한다.
"""

import hashlib
import uuid
from collections.abc import Awaitable, Callable

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from frontier_core.context.builder import HistoryItem, build_request
from frontier_core.context.gather import Gathered
from frontier_core.conversations.models import Conversation, Message
from frontier_core.conversations.schemas import ConversationCreate
from frontier_core.employees.service import get_active_employee
from frontier_core.errors import Conflict, NotFound, UpstreamError
from frontier_core.providers.base import AIProvider, AIProviderError

# (이번 질문, 직원 ID, 역할, 최근 것부터 놓은 이전 질문) → 붙일 자료
Gather = Callable[[str, str, str, list[str]], Awaitable[Gathered]]
# "그럼 하이닉스와 비교하면?"처럼 앞 질문의 종목을 이어받을 때 볼 이전 질문 수
EARLIER_QUESTIONS = 3


def request_fingerprint(conversation_id: uuid.UUID, content: str) -> str:
    return hashlib.sha256(f"{conversation_id}:{content}".encode()).hexdigest()


async def create_conversation(session: AsyncSession, data: ConversationCreate) -> Conversation:
    await get_active_employee(session, data.employee_id)
    conversation = Conversation(employee_id=data.employee_id, title=data.title, channel=data.channel, last_seq=0)
    session.add(conversation)
    await session.commit()
    await session.refresh(conversation)
    return conversation


async def get_conversation(session: AsyncSession, conversation_id: uuid.UUID) -> Conversation:
    conversation = await session.get(Conversation, conversation_id)
    if conversation is None:
        raise NotFound(f"conversation {conversation_id} not found")
    return conversation


async def list_conversations(
    session: AsyncSession, employee_id: str | None = None, limit: int = 50
) -> list[Conversation]:
    query = select(Conversation).order_by(Conversation.updated_at.desc()).limit(limit)
    if employee_id:
        query = query.where(Conversation.employee_id == employee_id)
    return list(await session.scalars(query))


async def list_messages(
    session: AsyncSession, conversation_id: uuid.UUID, after_seq: int = 0, limit: int = 100
) -> list[Message]:
    await get_conversation(session, conversation_id)
    query = (
        select(Message)
        .where(Message.conversation_id == conversation_id, Message.seq > after_seq)
        .order_by(Message.seq)
        .limit(limit)
    )
    return list(await session.scalars(query))


async def _append(session: AsyncSession, conversation_id: uuid.UUID, **fields) -> Message:
    """대화 행을 잠그고 다음 순번으로 메시지를 추가한다 (커밋은 호출자 책임)."""
    conversation = await session.get(Conversation, conversation_id, with_for_update=True)
    if conversation is None:
        raise NotFound(f"conversation {conversation_id} not found")
    conversation.last_seq += 1
    message = Message(id=uuid.uuid4(), conversation_id=conversation_id, seq=conversation.last_seq, **fields)
    session.add(message)
    return message


async def _find_reply(session: AsyncSession, ceo_message_id: uuid.UUID) -> Message | None:
    return await session.scalar(select(Message).where(Message.reply_to_id == ceo_message_id))


async def _save_ceo_message(
    session: AsyncSession, conversation_id: uuid.UUID, content: str, idempotency_key: str | None, trace_id: str
) -> Message:
    fingerprint = request_fingerprint(conversation_id, content)
    if idempotency_key:
        existing = await session.scalar(select(Message).where(Message.idempotency_key == idempotency_key))
        if existing is not None:
            if existing.request_hash != fingerprint:
                raise Conflict("Idempotency-Key was used with a different request")
            return existing
    message = await _append(
        session,
        conversation_id,
        role="ceo",
        content=content,
        idempotency_key=idempotency_key,
        request_hash=fingerprint,
        trace_id=trace_id,
        usage={},
    )
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        if idempotency_key:
            existing = await session.scalar(select(Message).where(Message.idempotency_key == idempotency_key))
            if existing is not None and existing.request_hash == fingerprint:
                return existing
        raise
    return message


async def post_message(
    session: AsyncSession,
    provider: AIProvider,
    conversation_id: uuid.UUID,
    content: str,
    recent_limit: int,
    idempotency_key: str | None = None,
    trace_id: str | None = None,
    gather: Gather | None = None,
) -> tuple[Message, Message, bool]:
    """반환: (CEO 메시지, 직원 응답, 새로 생성 여부)."""
    trace_id = trace_id or uuid.uuid4().hex
    conversation = await get_conversation(session, conversation_id)
    if conversation.status != "open":
        raise Conflict(f"conversation {conversation_id} is {conversation.status}")
    employee = await get_active_employee(session, conversation.employee_id)

    ceo_message = await _save_ceo_message(session, conversation_id, content, idempotency_key, trace_id)
    if (reply := await _find_reply(session, ceo_message.id)) is not None:
        return ceo_message, reply, False

    history_rows = await session.scalars(
        select(Message)
        .where(Message.conversation_id == conversation_id, Message.seq <= ceo_message.seq)
        .order_by(Message.seq.desc())
        .limit(recent_limit)
    )
    history = [HistoryItem(m.role, m.content) for m in reversed(list(history_rows))]
    earlier = [h.content for h in reversed(history[:-1]) if h.role == "ceo"][:EARLIER_QUESTIONS]
    # 자료 조회와 AI 호출 동안 읽기 트랜잭션을 열어 두지 않는다
    await session.commit()
    gathered = await gather(content, employee.id, employee.role, earlier) if gather else Gathered()
    request = build_request(
        employee.role,
        history,
        recent_limit,
        memories=gathered.memories,
        references=gathered.references,
        metadata={"trace_id": trace_id, "conversation_id": str(conversation_id)},
    )
    try:
        response = await provider.generate(request)
    except AIProviderError as exc:
        raise UpstreamError(f"AI provider failed: {exc}") from exc

    reply = await _append(
        session,
        conversation_id,
        role="employee",
        content=response.content,
        reply_to_id=ceo_message.id,
        provider=response.provider,
        model=response.model,
        prompt_version=request.prompt_version,
        usage={
            "input_tokens": response.input_tokens,
            "output_tokens": response.output_tokens,
            "latency_ms": response.latency_ms,
            # 붙인 자료 정보 (예: 사용한 기억·종목, 서비스 장애 여부)
            **gathered.info,
            "reference_count": len(gathered.references),
        },
        trace_id=trace_id,
    )
    try:
        await session.commit()
    except IntegrityError:
        # 같은 CEO 메시지에 대해 동시에 응답이 저장된 경우: 먼저 저장된 응답을 사용한다.
        await session.rollback()
        reply = await _find_reply(session, ceo_message.id)
        if reply is None:
            raise
        return ceo_message, reply, False
    return ceo_message, reply, True
