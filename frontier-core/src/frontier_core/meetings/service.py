"""제한된 직원 회의: 참여 직원이 라운드마다 한 번씩 발언하고(이전 발언 참고), 마지막에 CIO가 요약한다.

무한 토론 방지(MASTER_PROMPT §4): 참여 2~5명, 최대 3라운드, 토큰 예산 초과 시 즉시 중단(stopped_budget).
다수 의견 합의가 독립 검증을 대체하지 않으므로 요약에는 합의·이견·확인 필요 근거를 함께 적게 한다.
현재는 요청 안에서 동기 실행한다(MockProvider). 실제 AI 도입 시 업무 큐로 옮긴다.
"""

import uuid
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from frontier_core.context.builder import HistoryItem, build_request
from frontier_core.employees.service import get_active_employee
from frontier_core.errors import DomainError, NotFound, UpstreamError
from frontier_core.meetings.models import Meeting, MeetingMessage
from frontier_core.meetings.schemas import MeetingCreate
from frontier_core.providers.base import AIProvider, AIProviderError

SUMMARIZER_ID = "cio"
TRANSCRIPT_LIMIT = 15


def _transcript(messages: list[MeetingMessage]) -> str:
    return "\n".join(f"- (라운드 {m.round}) {m.employee_id}: {m.content}" for m in messages[-TRANSCRIPT_LIMIT:])


async def run_meeting(
    session: AsyncSession, provider: AIProvider, data: MeetingCreate, trace_id: str | None = None
) -> Meeting:
    if len(set(data.participants)) != len(data.participants):
        raise DomainError("participants must be unique")
    roles = {}
    for employee_id in data.participants:
        roles[employee_id] = (await get_active_employee(session, employee_id)).role
    summarizer = await get_active_employee(session, SUMMARIZER_ID)

    meeting = Meeting(
        id=uuid.uuid4(), topic=data.topic, participants=data.participants, max_rounds=data.max_rounds,
        token_limit=data.token_limit, tokens_used=0, status="completed", trace_id=trace_id,
    )
    session.add(meeting)
    messages: list[MeetingMessage] = []

    async def speak(employee_id: str, role: str, round_no: int, prompt: str) -> bool:
        """발언 1회. 반환: 예산 안이면 True."""
        request = build_request(role, [HistoryItem("ceo", prompt)], recent_limit=1,
                                metadata={"meeting_id": str(meeting.id)})
        response = await provider.generate(request)
        tokens = response.input_tokens + response.output_tokens
        meeting.tokens_used += tokens
        message = MeetingMessage(
            meeting_id=meeting.id, round=round_no, seq=len(messages), employee_id=employee_id,
            content=response.content, provider=response.provider, model=response.model,
            usage={"input_tokens": response.input_tokens, "output_tokens": response.output_tokens,
                   "prompt_version": request.prompt_version},
        )
        session.add(message)
        messages.append(message)
        return meeting.tokens_used <= meeting.token_limit

    try:
        within_budget = True
        for round_no in range(1, data.max_rounds + 1):
            for employee_id in data.participants:
                prompt = (
                    f"[회의 주제] {data.topic}\n[라운드 {round_no}/{data.max_rounds}]\n"
                    f"지금까지 발언:\n{_transcript(messages) or '(없음)'}\n\n"
                    "당신의 역할 관점에서 의견을 제시하라. 다른 의견에 동의만 하지 말고 근거로 반론·보완하라. "
                    "새로운 근거가 없으면 '추가 의견 없음'이라고 짧게 답하라."
                )
                if not await speak(employee_id, roles[employee_id], round_no, prompt):
                    within_budget = False
                    break
            if not within_budget:
                break
        if within_budget:
            await speak(
                SUMMARIZER_ID, summarizer.role, 0,
                f"[회의 주제] {data.topic}\n발언 기록:\n{_transcript(messages)}\n\n"
                "회의를 요약하라: 합의된 점, 이견, 확인이 필요한 근거, 다음 업무 제안. 투자 판단은 근거가 충분할 때만 제안한다.",
            )
            meeting.summary = messages[-1].content
        else:
            meeting.status = "stopped_budget"
            meeting.error = f"token budget exceeded: {meeting.tokens_used} > {meeting.token_limit}"
    except AIProviderError as exc:
        meeting.status, meeting.error = "failed", str(exc)[:500]
        meeting.finished_at = datetime.now(timezone.utc)
        await session.commit()
        raise UpstreamError(f"AI provider failed during meeting: {exc}") from exc
    meeting.finished_at = datetime.now(timezone.utc)
    await session.commit()
    await session.refresh(meeting)
    return meeting


async def get_meeting(session: AsyncSession, meeting_id: uuid.UUID) -> tuple[Meeting, list[MeetingMessage]]:
    meeting = await session.get(Meeting, meeting_id)
    if meeting is None:
        raise NotFound(f"meeting {meeting_id} not found")
    messages = list(await session.scalars(
        select(MeetingMessage).where(MeetingMessage.meeting_id == meeting_id).order_by(MeetingMessage.seq)
    ))
    return meeting, messages


async def list_meetings(session: AsyncSession, limit: int = 50) -> list[Meeting]:
    return list(await session.scalars(select(Meeting).order_by(Meeting.created_at.desc()).limit(limit)))
