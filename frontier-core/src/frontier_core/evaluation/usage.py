"""모의 계좌별 AI 사용량: 그 계좌에 낸 판단의 근거 업무가 쓴 토큰을 합산한다 (비교 그룹 평가에 붙인다).

요금은 공급자·모델에 따라 달라 금액으로 바꾸지 않는다. 판단으로 이어지지 않은 업무와 대화·회의의 토큰은 계좌를 알 수 없어 빠진다.
한 업무에서 여러 계좌의 판단이 나왔으면 각 계좌에 모두 더한다.
"""

from collections.abc import Sequence
from datetime import date
from typing import Any

from sqlalchemy import Date, cast, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from frontier_core.decisions.models import Decision
from frontier_core.tasks.models import Task


async def by_account(session: AsyncSession, account_ids: Sequence[str], start: date, end: date) -> dict[str, dict[str, Any]]:
    """한국 날짜로 start~end에 나온 판단만 센다. 과거 재생 판단은 가상 시각을 쓴다."""
    day = cast(func.timezone("Asia/Seoul", func.coalesce(Decision.as_of, Decision.created_at)), Date)
    rows = (await session.execute(
        select(Decision.paper_account_id, Decision.task_id, Task.tokens_used, Decision.knowledge)
        .outerjoin(Task, Task.id == Decision.task_id)
        .where(Decision.paper_account_id.in_(account_ids), day.between(start, end)))).all()
    usage = {i: {"decisions": 0, "reference_decisions": 0, "decisions_without_task": 0, "tasks": 0, "tokens": 0} for i in account_ids}
    seen = set()
    for account_id, task_id, tokens, knowledge in rows:
        item = usage[account_id]
        item["decisions"] += 1
        # 모델이 결과를 이미 알았을 수 있는 재생 판단. 하나라도 있으면 그 계좌의 성과는 참고용이다
        item["reference_decisions"] += knowledge in ("before_cutoff", "unknown")
        if task_id is None:
            item["decisions_without_task"] += 1
        elif (account_id, task_id) not in seen:
            seen.add((account_id, task_id))
            item["tasks"] += 1
            item["tokens"] += tokens
    return usage
