"""복기: AI 판단의 결과가 나오면 숨겼던 이후 가격과 뉴스를 공개하고, 왜 맞았거나 틀렸는지와 다음에 쓸 일반 교훈을 묻는다.

교훈은 lessons에 testing 상태로만 저장한다. 다른 기간의 사례로 재확인되기 전에는 기억 후보로 보내지 않으므로 어떤 AI 업무에도 들어가지 않는다.
"""

import re
import uuid
from datetime import timedelta
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import exists, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from frontier_core.academy.models import Lesson
from frontier_core.clients.analytics import AnalyticsClient, AnalyticsClientError
from frontier_core.context.market_context import fetch_news_lines, price_line
from frontier_core.decisions.models import Decision
from frontier_core.errors import Conflict, UpstreamError
from frontier_core.evaluation.models import DecisionEvaluation
from frontier_core.tasks.models import Task
from frontier_core.tasks.schemas import TaskCreate
from frontier_core.tasks.service import create_task
from frontier_core.tasks.structured import InvalidAnswer, Prepared, parse_json

# 다른 업무가 밀리지 않게 한 번에 쌓아 두는 복기 업무 수
MAX_WAITING = 5
NEWS_LIMIT = 20
# 특정 시기를 가리키는 표현. 교훈은 다른 기간에도 쓸 수 있어야 한다
_DATED = re.compile(r"(?:19|20)\d{2}|\d{1,2}\s*월\s*\d{1,2}\s*일")

FORMAT_GUIDE = """\

답변은 아래 형식의 JSON 객체 하나만 쓴다. 다른 글은 쓰지 마라.
{"verdict": "right|wrong|unclear", "why": "결과가 그렇게 된 이유", "missed": ["판단할 때 이미 볼 수 있었는데 놓친 것"], \
"lesson": {"rule": "다음에 쓸 규칙", "applies_when": "이 규칙이 해당하는 조건"} 또는 null}
- 결과가 좋아도 근거가 틀렸으면 wrong, 운으로 보이면 unclear로 쓴다.
- lesson은 다른 종목과 다른 시기에도 확인할 수 있는 규칙이어야 하고, 조건이 맞을 때 앞으로 주가가 시장보다 오를지 내릴지가 분명해야 한다. \
종목 이름, 연도, 날짜를 쓰지 마라. 한 번의 우연으로 보이면 null로 쓴다."""


class LessonDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rule: str = Field(min_length=10, max_length=500)
    applies_when: str = Field(min_length=5, max_length=500)


class RetrospectiveAnswer(BaseModel):
    model_config = ConfigDict(extra="forbid")

    verdict: Literal["right", "wrong", "unclear"]
    why: str = Field(min_length=1, max_length=3000)
    missed: list[str] = Field(max_length=10)
    lesson: LessonDraft | None


def check_general(lesson: LessonDraft, instrument_id: str, name: str | None) -> None:
    """한 종목·한 시기의 사실을 적은 것은 교훈으로 받지 않는다."""
    text = f"{lesson.rule} {lesson.applies_when}"
    if _DATED.search(text):
        raise InvalidAnswer("lesson must not mention a year or date")
    if any(word and word.lower() in text.lower() for word in (instrument_id, instrument_id.partition(":")[2], name)):
        raise InvalidAnswer("lesson must not mention the instrument")


def _percent(value: Any) -> str:
    return "자료 없음" if value is None else f"{value * 100:+.2f}%"


async def prepare(session: AsyncSession, task: Task, analytics: AnalyticsClient | None) -> Prepared:
    if analytics is None:
        raise UpstreamError("analytics client is not configured")
    horizon = task.params["horizon_days"]
    decision = await session.get(Decision, uuid.UUID(task.params["decision_id"]))
    result = await session.scalar(select(DecisionEvaluation).where(
        DecisionEvaluation.decision_id == decision.id, DecisionEvaluation.horizon_days == horizon))
    if result is None or result.status != "evaluated":
        raise Conflict("decision has no evaluated outcome")
    decided = decision.as_of or decision.created_at
    revealed = decided + timedelta(days=horizon)
    snapshot = (decision.context_snapshot or {}).get("data") or {}
    # 판단 당시 자료와 나중에 공개한 자료를 구분해서 적는다
    references = [f"[판단 당시] {line}" for line in [price_line(snapshot) if snapshot.get("name") else None] if line]
    references += [f"[판단 근거] {e.get('note', '')}: {e.get('value', '')}"[:800] for e in decision.evidence]
    references.append(
        f"[공개된 결과] {horizon}일 뒤 {result.eval_date} 종가까지 수익률 {_percent(result.price_return)}, "
        f"같은 기간 시장 기준 ETF {_percent(result.market_return)}")
    try:
        references += [f"[이후 공개] {line}" for line in await fetch_news_lines(
            analytics, decision.instrument_id, revealed, result.synthetic, NEWS_LIMIT, after=decided, request_id=task.trace_id)]
    except AnalyticsClientError as exc:
        raise UpstreamError(str(exc)[:300]) from exc

    def parse(content: str, _: dict[str, str]) -> RetrospectiveAnswer:
        answer = parse_json(content, RetrospectiveAnswer)
        if answer.lesson:
            check_general(answer.lesson, decision.instrument_id, snapshot.get("name"))
        return answer

    async def save(session: AsyncSession, task: Task, answer: RetrospectiveAnswer, meta: dict[str, Any]) -> None:
        if answer.lesson is None:
            return
        rule, applies_when = " ".join(answer.lesson.rule.split()), " ".join(answer.lesson.applies_when.split())
        # 이미 시험했거나 시험 중인 교훈은 다시 시험하지 않는다 (될 때까지 반복하면 우연히 통과한다)
        same = await session.scalar(select(Lesson.id).where(
            Lesson.employee_id == task.employee_id, Lesson.rule == rule, Lesson.applies_when == applies_when,
            Lesson.horizon_days == horizon, Lesson.provider == meta["provider"], Lesson.synthetic == result.synthetic).limit(1))
        if same is None:
            same = uuid.uuid4()
            session.add(Lesson(
                id=same, decision_id=decision.id, task_id=task.id, employee_id=task.employee_id, rule=rule,
                applies_when=applies_when, horizon_days=horizon, run_mode=task.run_mode, provider=meta["provider"],
                synthetic=result.synthetic, learned_until=revealed, status="testing", examined=0, applied=0, hits=0))
        task.result_meta = {**task.result_meta, "lesson_id": str(same)}

    return Prepared("retrospective", FORMAT_GUIDE, parse, save, references)


async def plan_retrospectives(session: AsyncSession, horizon: int) -> int:
    """결과가 나온 AI 판단의 복기 업무를 만든다. 반환: 만든 수."""
    if horizon == 0:
        return 0
    waiting = await session.scalar(select(func.count()).select_from(Task).where(
        Task.kind == "retrospective", Task.status.in_(("queued", "running"))))
    if waiting >= MAX_WAITING:
        return 0
    decisions = (await session.scalars(
        select(Decision).join(DecisionEvaluation, DecisionEvaluation.decision_id == Decision.id)
        .where(DecisionEvaluation.horizon_days == horizon, DecisionEvaluation.status == "evaluated",
               Decision.model.is_not(None),
               ~exists().where(Task.dedupe_key == func.concat("retrospective:", Decision.id, ":", horizon)))
        .order_by(func.coalesce(Decision.as_of, Decision.created_at)).limit(MAX_WAITING - waiting))).all()
    created = 0
    for decision in decisions:
        size = f" {decision.quantity}주" if decision.quantity else ""
        try:
            await create_task(
                session, TaskCreate(
                    employee_id=decision.employee_id, kind="review", title=f"[판단 복기] {decision.instrument_id}",
                    instruction=(f"{decision.instrument_id}에 대해 네가 내린 판단의 결과가 나왔다. 판단 당시 자료와 이후 공개된 자료를 "
                                 f"비교해 복기하라.\n판단: {decision.action}{size}\n이유: {decision.rationale}"),
                    priority=2, dedupe_key=f"retrospective:{decision.id}:{horizon}"),
                origin="employee", origin_ref=f"decision:{decision.id}", trace_id=decision.trace_id, commit=False,
                run_mode="replay" if decision.as_of else "normal",
                as_of=decision.as_of + timedelta(days=horizon) if decision.as_of else None,
                kind="retrospective", params={"decision_id": str(decision.id), "horizon_days": horizon})
        except Conflict:
            # 대기 상한 초과·직원 비활성: 다음 확인 때 다시 시도한다
            break
        created += 1
    await session.commit()
    return created
