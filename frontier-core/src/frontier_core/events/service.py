"""이벤트 처리: 수신함에 저장(중복이면 기존 기록 반환) → 처리 규칙에 따라 담당 직원 업무 생성.

규칙(초기): price_jump·volume_spike → 시장 분석가 분석 업무(우선순위 7). 합성 데이터 이벤트는 설정에 따라 무시한다.
같은 이벤트로 업무가 두 번 생기지 않도록 업무 dedupe_key = "event:<event_id>".
"""

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from frontier_core.errors import Conflict
from frontier_core.events.models import InboundEvent
from frontier_core.events.schemas import MarketEventIn
from frontier_core.tasks.schemas import TaskCreate
from frontier_core.tasks.service import create_task

EVENT_RULES: dict[str, dict] = {
    "price_jump": {"employee_id": "market-analyst", "priority": 7, "label": "가격 급변"},
    "volume_spike": {"employee_id": "market-analyst", "priority": 6, "label": "거래량 급증"},
}


def task_for_event(event: MarketEventIn) -> TaskCreate | None:
    rule = EVENT_RULES.get(event.type)
    if rule is None:
        return None
    details = ", ".join(f"{k}={v}" for k, v in sorted(event.payload.items()))
    return TaskCreate(
        employee_id=rule["employee_id"],
        kind="analysis",
        title=f"[{rule['label']}] {event.instrument_id} {event.trade_date}",
        instruction=(
            f"시장 이벤트를 분석하라. 유형: {event.type}, 종목: {event.instrument_id}, 거래일: {event.trade_date}, "
            f"데이터 출처: {event.data_source}{' (합성 데이터)' if event.synthetic else ''}, 세부: {details}. "
            "원인 후보, 확인이 필요한 근거(공시·뉴스), 후속 조치 제안을 정리하라. 투자 판단은 근거가 충분할 때만 제안한다."
        ),
        priority=rule["priority"],
        dedupe_key=f"event:{event.event_id}",
    )


async def receive_event(
    session: AsyncSession, event: MarketEventIn, process_synthetic: bool
) -> tuple[InboundEvent, bool]:
    """반환: (수신 기록, 중복 여부)."""
    existing = await session.get(InboundEvent, event.event_id)
    if existing is not None:
        return existing, True

    record = InboundEvent(
        event_id=event.event_id,
        source_service=event.source_service,
        type=event.type,
        schema_version=event.schema_version,
        instrument_id=event.instrument_id,
        occurred_at=event.occurred_at,
        available_at=event.available_at,
        synthetic=event.synthetic,
        payload={**event.payload, "trade_date": event.trade_date, "data_source": event.data_source},
        trace_id=event.trace_id,
        disposition="ignored_type",
    )
    task_data = task_for_event(event)
    if task_data is not None and event.synthetic and not process_synthetic:
        record.disposition = "ignored_synthetic"
    elif task_data is not None:
        try:
            task, _ = await create_task(
                session, task_data, origin="event", origin_ref=str(event.event_id), trace_id=event.trace_id,
                commit=False,
            )
            record.task_id = task.id
            record.disposition = "task_created"
        except Conflict as exc:
            # 대기 상한 초과 등: 이벤트는 기록하고 업무는 만들지 않는다.
            record.disposition = f"task_rejected: {exc.message}"[:30]
    session.add(record)
    try:
        await session.commit()
    except IntegrityError:
        # 동시에 같은 이벤트가 들어온 경우
        await session.rollback()
        existing = await session.get(InboundEvent, event.event_id)
        if existing is None:
            raise
        return existing, True
    await session.refresh(record)
    return record, False
