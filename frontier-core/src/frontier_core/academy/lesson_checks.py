"""교훈 재확인: 교훈을 배운 기간보다 뒤에 나온 다른 판단 사례에 적용해 보고, 우연보다 확실히 잘 맞을 때만 기억 후보로 보낸다.

- 묻는 사람은 교훈을 쓴 직원이 아니라 리스크 관리자다. 사례의 종목 이름·날짜·결과는 가리고 판단 당시 지표만 보여 준다.
- 방향이 맞았는지는 코드가 계산한다. 시장 기준 ETF 수익률이 있으면 시장보다 나았는지로 본다.
- 적용된 사례가 TARGET_APPLIED건이 되었을 때 한 번만 판정한다. 중간에 여러 번 판정하면 우연히 통과하는 교훈이 늘어난다.
- 교훈을 많이 만들수록 기준을 높인다(교훈 수로 나눈 유의수준).
- 확인된 교훈도 후보일 뿐이다. 기억으로 승격하려면 기존 검증 절차(academy/review.py)를 거쳐야 한다.
"""

import uuid
from collections.abc import Mapping
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from math import comb
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import String, and_, cast, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from frontier_core.academy.models import Lesson, LessonCheck, MemoryOutbox
from frontier_core.academy.review import REVIEWER_ID
from frontier_core.context.market_context import financial_line, price_line
from frontier_core.decisions.knowledge import classify
from frontier_core.decisions.models import Decision
from frontier_core.errors import Conflict
from frontier_core.evaluation.models import DecisionEvaluation
from frontier_core.tasks.models import Task
from frontier_core.tasks.schemas import TaskCreate
from frontier_core.tasks.service import create_task
from frontier_core.tasks.structured import Prepared, parse_json

TARGET_APPLIED = 20
# 이만큼 봐도 적용되는 사례가 모자라면 판정하지 못한 것으로 끝낸다
MAX_EXAMINED = 100
SIGNIFICANCE = 0.05
MAX_WAITING = 5
# 한 번에 살펴볼 사례 수
CASE_POOL = 500
SOURCE = "core.lesson"
HIDDEN = "가림"

FORMAT_GUIDE = """\

답변은 아래 형식의 JSON 객체 하나만 쓴다. 다른 글은 쓰지 마라.
{"applies": true 또는 false, "direction": "up|down" 또는 null, "reason": "이유"}
- 자료가 교훈의 조건에 해당하면 applies를 true로 하고, 교훈대로라면 주가가 시장보다 오를지(up) 내릴지(down)를 쓴다.
- 해당하지 않거나 자료로 알 수 없으면 applies는 false, direction은 null이다. 교훈이 옳은지는 평가하지 마라."""


class CheckAnswer(BaseModel):
    model_config = ConfigDict(extra="forbid")

    applies: bool
    direction: Literal["up", "down"] | None
    reason: str = Field(min_length=1, max_length=1000)

    def called(self) -> str:
        return self.direction if self.applies and self.direction else "none"


def hidden_case(snapshot: dict[str, Any]) -> list[str]:
    """판단 당시 자료에서 종목과 시기를 알아볼 수 있는 값을 가린다. 가격 수준은 남으므로 완전한 가림은 아니다."""
    masked = {**snapshot, "name": "어느 종목", "instrument_id": HIDDEN, "last_trade_date": HIDDEN}
    line = price_line(masked)
    lines = [line] if line else []
    for report in snapshot.get("financials") or []:
        lines.append(financial_line(masked, {**report, "period_end": HIDDEN, "available_at": HIDDEN}))
    return lines


def chance_rate(calls: list[tuple[str, bool]], up_rate: float) -> float:
    """교훈 없이 같은 방향으로 찍었을 때 맞을 확률. 오르기만 한 기간에 '오른다'만 맞힌 교훈을 걸러 낸다. 최소 0.5."""
    expected = [up_rate if direction == "up" else 1 - up_rate for direction, _ in calls]
    return max(0.5, sum(expected) / len(expected))


def tail_probability(hits: int, total: int, rate: float) -> float:
    """rate의 확률로 찍었을 때 hits번 이상 맞을 확률."""
    return sum(comb(total, k) * rate**k * (1 - rate) ** (total - k) for k in range(hits, total + 1))


def conclude(calls: list[tuple[str, bool]], up_rate: float, lessons_tested: int) -> tuple[str, float]:
    """반환: (판정, 우연히 이만큼 맞을 확률)."""
    hits, rate = sum(hit for _, hit in calls), chance_rate(calls, up_rate)
    probability = tail_probability(hits, len(calls), rate)
    if probability <= SIGNIFICANCE / max(1, lessons_tested):
        return "confirmed", probability
    return ("refuted" if hits <= rate * len(calls) else "inconclusive"), probability


def _outcome(result: DecisionEvaluation) -> Decimal:
    return result.price_return - (result.market_return or Decimal(0))


async def prepare(session: AsyncSession, task: Task) -> Prepared:
    lesson = await session.get(Lesson, uuid.UUID(task.params["lesson_id"]))
    decision = await session.get(Decision, uuid.UUID(task.params["decision_id"]))
    if lesson.status != "testing":
        raise Conflict(f"lesson is already {lesson.status}")
    result = await session.scalar(select(DecisionEvaluation).where(
        DecisionEvaluation.decision_id == decision.id, DecisionEvaluation.horizon_days == lesson.horizon_days))

    async def save(session: AsyncSession, task: Task, answer: CheckAnswer, meta: dict[str, Any]) -> None:
        locked = await session.get(Lesson, lesson.id, with_for_update=True, populate_existing=True)
        if locked.status != "testing":
            return
        direction, outcome = answer.called(), _outcome(result)
        hit = None if direction == "none" else (outcome > 0 if direction == "up" else outcome < 0)
        session.add(LessonCheck(lesson_id=locked.id, decision_id=decision.id, task_id=task.id, direction=direction,
                                outcome_return=outcome, hit=hit))
        locked.examined += 1
        locked.applied += hit is not None
        locked.hits += bool(hit)
        await session.flush()
        if locked.applied >= TARGET_APPLIED or locked.examined >= MAX_EXAMINED:
            await _finish(session, locked)

    return Prepared("lesson_check", FORMAT_GUIDE, lambda content, _: parse_json(content, CheckAnswer), save,
                    hidden_case((decision.context_snapshot or {}).get("data") or {}))


async def _finish(session: AsyncSession, lesson: Lesson) -> None:
    checks = (await session.scalars(select(LessonCheck).where(LessonCheck.lesson_id == lesson.id))).all()
    status, probability = "inconclusive", None
    if lesson.applied >= TARGET_APPLIED:
        # 지금까지 만든 모든 교훈을 센다 (판정하지 못한 것도 시도한 것이다)
        tested = await session.scalar(select(func.count()).select_from(Lesson).where(
            Lesson.provider == lesson.provider, Lesson.synthetic == lesson.synthetic))
        up_rate = sum(c.outcome_return > 0 for c in checks) / len(checks)
        status, probability = conclude([(c.direction, c.hit) for c in checks if c.hit is not None], up_rate, tested)
    lesson.status, lesson.concluded_at, lesson.chance_probability = status, datetime.now(timezone.utc), probability
    # 남은 재확인은 더 필요 없다
    await session.execute(update(Task).where(
        Task.kind == "lesson_check", Task.status == "queued", Task.params["lesson_id"].astext == str(lesson.id),
    ).values(status="cancelled", finished_at=func.now()))
    if status == "confirmed":
        session.add(MemoryOutbox(task_id=lesson.task_id, payload=candidate(lesson), idempotency_key=f"lesson:{lesson.id}",
                                 status="pending", attempts=0))


def candidate(lesson: Lesson) -> dict[str, Any]:
    """확인된 교훈 → memory 후보 요청 본문. mock AI나 합성 데이터로 얻은 교훈은 dev로 보내 승격되지 않게 한다."""
    dev = lesson.provider == "mock" or lesson.synthetic
    return {
        "namespace": f"employee:{lesson.employee_id}",
        "kind": "procedural",
        "content": (f"[교훈] {lesson.rule}\n조건: {lesson.applies_when}\n"
                    f"재확인: 배운 기간 뒤의 다른 사례 {lesson.applied}건에 적용해 {lesson.hits}건에서 "
                    f"{lesson.horizon_days}일 뒤 방향이 맞음"),
        "mode": "dev" if dev else ("replay" if lesson.run_mode == "replay" else "paper"),
        "source": SOURCE,
        "source_ref": f"lesson:{lesson.id}",
        "observed_at": lesson.concluded_at.isoformat(),
        "metadata": {
            "lesson_id": str(lesson.id), "decision_id": str(lesson.decision_id), "provider": lesson.provider,
            "run_mode": lesson.run_mode, "learned_until": lesson.learned_until.isoformat(), "examined": lesson.examined,
            "applied": lesson.applied, "hits": lesson.hits, "chance_probability": float(lesson.chance_probability),
        },
    }


async def list_lessons(session: AsyncSession, status: str | None, limit: int) -> list[Lesson]:
    query = select(Lesson).order_by(Lesson.created_at.desc()).limit(limit)
    return list(await session.scalars(query.where(Lesson.status == status) if status else query))


async def _cases(session: AsyncSession, lesson: Lesson, model: str, cutoffs: Mapping[str, date], limit: int) -> list[Decision]:
    """배운 기간이 끝난 뒤의 판단 사례. 묻는 모델이 결과를 알고 있을 수 있는 사례와 기간이 겹치는 같은 종목 사례는 뺀다."""
    decided_at = func.coalesce(Decision.as_of, Decision.created_at)
    used = list(await session.scalars(select(Decision).join(
        Task, and_(Task.kind == "lesson_check", Task.params["lesson_id"].astext == str(lesson.id),
                   Task.params["decision_id"].astext == cast(Decision.id, String)))))
    windows: dict[str, list[datetime]] = {}
    for decision in used:
        windows.setdefault(decision.instrument_id, []).append(decision.as_of or decision.created_at)
    rows = await session.scalars(
        select(Decision).join(DecisionEvaluation, DecisionEvaluation.decision_id == Decision.id)
        .where(DecisionEvaluation.horizon_days == lesson.horizon_days, DecisionEvaluation.status == "evaluated",
               DecisionEvaluation.synthetic == lesson.synthetic, decided_at >= lesson.learned_until,
               Decision.id.not_in([d.id for d in used]),
               # 실시간 판단은 그때 쓰던 모델이면 결과를 알 수 없다
               or_(Decision.as_of.is_not(None), Decision.model == model))
        .order_by(decided_at, Decision.id).limit(CASE_POOL))
    found: list[Decision] = []
    for decision in rows:
        when = decision.as_of or decision.created_at
        taken = windows.setdefault(decision.instrument_id, [])
        if decision.as_of is not None and classify(model, decision.as_of, cutoffs) != "after_cutoff":
            continue
        if any(abs(when - other) < timedelta(days=lesson.horizon_days) for other in taken):
            continue
        taken.append(when)
        found.append(decision)
        if len(found) == limit:
            break
    return found


async def plan_checks(session: AsyncSession, provider: str, model: str, cutoffs: Mapping[str, date]) -> int:
    """시험 중인 교훈마다 아직 써 보지 않은 사례로 재확인 업무를 만든다. 반환: 만든 수."""
    waiting = await session.scalar(select(func.count()).select_from(Task).where(
        Task.kind == "lesson_check", Task.status.in_(("queued", "running"))))
    room, created = MAX_WAITING - waiting, 0
    if room <= 0:
        return 0
    lessons = (await session.scalars(select(Lesson).where(Lesson.status == "testing", Lesson.provider == provider)
                                     .order_by(Lesson.created_at))).all()
    for lesson in lessons:
        for decision in await _cases(session, lesson, model, cutoffs, room - created):
            try:
                await create_task(
                    session, TaskCreate(
                        employee_id=REVIEWER_ID, kind="review", title="[교훈 재확인]",
                        instruction=(f"다음 교훈이 아래 사례에 해당하는지 판단하라. 사례의 종목과 시기는 일부러 가렸다.\n"
                                     f"교훈: {lesson.rule}\n조건: {lesson.applies_when}\n예측 기간: {lesson.horizon_days}일"),
                        priority=1, dedupe_key=f"lesson-check:{lesson.id}:{decision.id}"),
                    origin="employee", origin_ref=f"lesson:{lesson.id}", commit=False,
                    kind="lesson_check", params={"lesson_id": str(lesson.id), "decision_id": str(decision.id)})
            except Conflict:
                # 대기 상한 초과·직원 비활성: 다음 확인 때 다시 시도한다
                await session.commit()
                return created
            created += 1
        if created >= room:
            break
    await session.commit()
    return created
