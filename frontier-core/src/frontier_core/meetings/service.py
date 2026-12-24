"""제한된 직원 회의: 참여 직원이 라운드마다 한 번씩 발언하고(이전 발언 참고), 마지막에 CIO가 요약한다.

무한 토론 방지(MASTER_PROMPT §4): 참여 2~5명, 최대 3라운드, 토큰 예산 초과 시 즉시 중단(stopped_budget).
다수 의견 합의가 독립 검증을 대체하지 않으므로 요약에는 합의·이견·확인 필요 근거를 함께 적게 한다.
자료는 회의를 시작할 때 한 번만 모아 모두에게 똑같이 준다. 발언마다 저장하므로 중간에 멈춰도 그때까지의 기록과 사용량이 남는다.
요청 안에서 바로 실행하거나(run_meeting) 업무 큐에 맡긴다(request_meeting → worker가 hold_meeting).
"""

import uuid
from collections.abc import Awaitable, Callable
from datetime import datetime, timezone

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from frontier_core.context.builder import HistoryItem, build_request
from frontier_core.context.gather import Gathered
from frontier_core.employees.service import get_active_employee
from frontier_core.errors import DomainError, NotFound, UpstreamError
from frontier_core.meetings.models import Meeting, MeetingMessage
from frontier_core.meetings.schemas import MeetingCreate
from frontier_core.providers.base import AIProvider, AIProviderError
from frontier_core.tasks.models import Task
from frontier_core.tasks.schemas import TaskCreate
from frontier_core.tasks.service import create_task

SUMMARIZER_ID = "cio"
TRANSCRIPT_LIMIT = 15
# 업무 하나로 회의 전체를 진행하므로 다른 업무보다 오래 기다린다
TASK_TIMEOUT_SECONDS = 1800
Gather = Callable[[str], Awaitable[Gathered]]


def _transcript(messages: list[MeetingMessage]) -> str:
    return "\n".join(f"- (라운드 {m.round}) {m.employee_id}: {m.content}" for m in messages[-TRANSCRIPT_LIMIT:])


async def _create(session: AsyncSession, data: MeetingCreate, status: str, trace_id: str | None) -> Meeting:
    if len(set(data.participants)) != len(data.participants):
        raise DomainError("participants must be unique")
    for employee_id in [*data.participants, SUMMARIZER_ID]:
        await get_active_employee(session, employee_id)
    meeting = Meeting(
        id=uuid.uuid4(), topic=data.topic, participants=data.participants, max_rounds=data.max_rounds,
        token_limit=data.token_limit, tokens_used=0, status=status, trace_id=trace_id, context={},
    )
    session.add(meeting)
    return meeting


async def request_meeting(session: AsyncSession, data: MeetingCreate, trace_id: str | None = None) -> Meeting:
    """회의를 업무 큐에 넣는다. 다시 시도하면 AI를 처음부터 또 부르므로 한 번만 시도한다."""
    meeting = await _create(session, data, "queued", trace_id)
    await session.flush()
    task, _ = await create_task(
        session,
        # 사용량 한도는 회의가 직접 지킨다. 업무 한도에 걸려 끝난 회의가 실패로 바뀌지 않게 넉넉히 둔다
        TaskCreate(employee_id=SUMMARIZER_ID, title=f"회의: {data.topic}"[:200], instruction=data.topic,
                   max_attempts=1, timeout_seconds=TASK_TIMEOUT_SECONDS, token_limit=1_000_000),
        trace_id=trace_id, commit=False, kind="meeting", params={"meeting_id": str(meeting.id)},
    )
    meeting.task_id = task.id
    await session.commit()
    await session.refresh(meeting)
    return meeting


async def run_meeting(
    session: AsyncSession, provider: AIProvider, data: MeetingCreate, trace_id: str | None = None, gather: Gather | None = None
) -> Meeting:
    meeting = await _create(session, data, "running", trace_id)
    await session.commit()
    return await hold_meeting(session, provider, meeting, gather)


async def hold_meeting(session: AsyncSession, provider: AIProvider, meeting: Meeting, gather: Gather | None = None) -> Meeting:
    meeting.status = "running"
    await session.commit()
    try:
        return await _hold(session, provider, meeting, await gather(meeting.topic) if gather else Gathered())
    except AIProviderError as exc:
        await _finish(session, meeting, "failed", str(exc)[:500])
        raise UpstreamError(f"AI provider failed during meeting: {exc}") from exc
    except Exception as exc:
        await session.rollback()
        await _finish(session, meeting, "failed", type(exc).__name__)
        raise


async def _finish(session: AsyncSession, meeting: Meeting, status: str, error: str | None = None) -> Meeting:
    meeting.status, meeting.error, meeting.finished_at = status, error, datetime.now(timezone.utc)
    await session.commit()
    await session.refresh(meeting)
    return meeting


async def _hold(session: AsyncSession, provider: AIProvider, meeting: Meeting, gathered: Gathered) -> Meeting:
    meeting.context = {**gathered.info, "references": gathered.references, "memories": gathered.memories}
    roles = {e: (await get_active_employee(session, e)).role for e in {*meeting.participants, SUMMARIZER_ID}}
    messages: list[MeetingMessage] = []

    async def speak(employee_id: str, round_no: int, prompt: str) -> bool:
        """발언 1회. 반환: 예산 안이면 True."""
        request = build_request(roles[employee_id], [HistoryItem("ceo", prompt)], recent_limit=1, memories=gathered.memories,
                                references=gathered.references, metadata={"meeting_id": str(meeting.id)})
        response = await provider.generate(request)
        meeting.tokens_used += response.input_tokens + response.output_tokens
        message = MeetingMessage(
            meeting_id=meeting.id, round=round_no, seq=len(messages), employee_id=employee_id,
            content=response.content, provider=response.provider, model=response.model,
            usage={"input_tokens": response.input_tokens, "output_tokens": response.output_tokens,
                   "prompt_version": request.prompt_version},
        )
        session.add(message)
        messages.append(message)
        await session.commit()
        return meeting.tokens_used <= meeting.token_limit

    for round_no in range(1, meeting.max_rounds + 1):
        for employee_id in meeting.participants:
            within_budget = await speak(
                employee_id, round_no,
                f"[회의 주제] {meeting.topic}\n[라운드 {round_no}/{meeting.max_rounds}]\n"
                f"지금까지 발언:\n{_transcript(messages) or '(없음)'}\n\n"
                "당신의 역할 관점에서 의견을 제시하라. 다른 의견에 동의만 하지 말고 근거로 반론·보완하라. "
                "참고 자료의 값을 쓸 때는 출처와 시점을 적어라. 새로운 근거가 없으면 '추가 의견 없음'이라고 짧게 답하라.",
            )
            if not within_budget:
                return await _finish(session, meeting, "stopped_budget",
                                     f"token budget exceeded: {meeting.tokens_used} > {meeting.token_limit}")
    await speak(
        SUMMARIZER_ID, 0,
        f"[회의 주제] {meeting.topic}\n발언 기록:\n{_transcript(messages)}\n\n"
        "회의를 요약하라: 합의된 점, 이견, 확인이 필요한 근거, 다음 업무 제안. 투자 판단은 근거가 충분할 때만 제안한다.",
    )
    meeting.summary = messages[-1].content
    return await _finish(session, meeting, "completed")


async def settle_abandoned(session: AsyncSession) -> int:
    """맡은 업무가 취소되거나 worker가 멈춰 끝난 회의를 실패로 정리한다."""
    result = await session.execute(
        update(Meeting)
        .where(Meeting.status.in_(("queued", "running")), Meeting.task_id == Task.id, Task.status.in_(("failed", "cancelled")))
        .values(status="failed", error=Task.error, finished_at=datetime.now(timezone.utc))
        .execution_options(synchronize_session=False)
    )
    await session.commit()
    return result.rowcount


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
