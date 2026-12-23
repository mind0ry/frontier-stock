"""execution 이벤트 처리: 주문 결과는 해당 판단에 반영하고, 계좌 차단은 리스크 관리자 점검 업무를 만든다."""

from sqlalchemy.ext.asyncio import AsyncSession

from frontier_core.context.builder import reference_block
from frontier_core.decisions import orders
from frontier_core.errors import Conflict
from frontier_core.events.models import InboundEvent
from frontier_core.events.schemas import AccountBlockedPayload, ExecutionEventIn, OrderFinishedPayload
from frontier_core.tasks.schemas import TaskCreate
from frontier_core.tasks.service import create_task


async def handle(session: AsyncSession, event: ExecutionEventIn) -> InboundEvent:
    """수신 기록을 만든다 (저장과 커밋은 호출자)."""
    record = InboundEvent(
        event_id=event.event_id, source_service=event.source_service, type=event.type, schema_version=event.schema_version,
        instrument_id=event.instrument_id, occurred_at=event.occurred_at, available_at=event.occurred_at,
        synthetic=event.synthetic, payload=event.payload.model_dump(mode="json"), trace_id=event.trace_id, disposition="",
    )
    if isinstance(event.payload, OrderFinishedPayload):
        record.disposition = await orders.apply_event(session, record.payload)
        return record
    try:
        task, _ = await create_task(
            session, _blocked_task(event, event.payload), origin="event", origin_ref=str(event.event_id),
            trace_id=event.trace_id, commit=False)
        record.task_id, record.disposition = task.id, "task_created"
    except Conflict as exc:
        record.disposition = f"task_rejected: {exc.message}"[:30]
    return record


def _blocked_task(event: ExecutionEventIn, payload: AccountBlockedPayload) -> TaskCreate:
    details = reference_block([f"계좌: {payload.account_name}, 사유: {payload.reason}"])
    return TaskCreate(
        employee_id="risk-manager", kind="analysis", title=f"[계좌 차단] {payload.account_name}", priority=9,
        instruction=("주문 서비스가 장부와 증권사 기록의 차이를 발견해 이 계좌의 매수를 막았다. 가능한 원인, CEO가 확인할 기록, "
                     f"해제 전에 충족할 조건을 정리하라. 해제는 CEO만 할 수 있다.{details}"),
        dedupe_key=f"event:{event.event_id}",
    )
