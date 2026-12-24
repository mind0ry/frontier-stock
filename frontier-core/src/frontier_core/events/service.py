"""이벤트 처리: 수신함에 저장(중복이면 기존 기록 반환) → 처리 규칙에 따라 담당 직원 업무 생성.

execution 이벤트(주문 결과·계좌 차단)는 execution.py가 처리한다.
replay 이벤트(mode=replay)는 업무를 run_mode=replay, as_of=가상 시각으로 만든다(설정으로 끌 수 있음).

규칙(초기): price_jump·volume_spike → 시장 분석가 분석 업무(우선순위 7), disclosure → 기업 분석가, news → 시장 분석가.
합성 데이터 이벤트는 설정에 따라 무시한다.
같은 이벤트로 업무가 두 번 생기지 않도록 업무 dedupe_key = "event:<event_id>".
"""

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from frontier_core.context.builder import reference_block
from frontier_core.errors import Conflict
from frontier_core.events import execution
from frontier_core.events.models import InboundEvent
from frontier_core.events.schemas import ExecutionEventIn, MarketEventIn
from frontier_core.tasks.schemas import TaskCreate
from frontier_core.tasks.service import create_task

EVENT_RULES: dict[str, dict] = {
    "price_jump": {"employee_id": "market-analyst", "priority": 7, "label": "가격 급변"},
    "volume_spike": {"employee_id": "market-analyst", "priority": 6, "label": "거래량 급증"},
    "disclosure": {"employee_id": "company-analyst", "priority": 6, "label": "공시"},
    "news": {"employee_id": "market-analyst", "priority": 4, "label": "뉴스"},
}


def task_for_event(event: MarketEventIn) -> TaskCreate | None:
    rule = EVENT_RULES.get(event.type)
    if rule is None:
        return None
    details = ", ".join(f"{k}={v}" for k, v in sorted(event.payload.items()))
    request = "원인 후보, 확인이 필요한 근거(공시·뉴스), 후속 조치 제안을 정리하라. 투자 판단은 근거가 충분할 때만 제안한다."
    references = ""
    if event.type in ("disclosure", "news"):
        # 제목은 외부 글이므로 지시문에 섞지 않고 참고 자료 구역에 넣는다.
        references, details = reference_block([details]), "아래 참고자료"
        request = "제목과 링크만 있고 본문은 없다. 예상되는 영향, 원문에서 확인할 점, 후속 조치 제안을 정리하고 본문 내용을 추측하지 마라."
    replay = event.mode == "replay"
    prefix = "[REPLAY] " if replay else ""
    clock = (
        f"이 업무는 과거 재현이다. 현재 시각을 {event.as_of.isoformat() if event.as_of else event.available_at.isoformat()}로 "
        "간주하고 그 이후의 정보(사후 결과·이후 뉴스)를 사용하지 마라. "
        if replay
        else ""
    )
    return TaskCreate(
        employee_id=rule["employee_id"],
        kind="analysis",
        title=f"{prefix}[{rule['label']}] {event.instrument_id} {event.trade_date}",
        instruction=(
            f"{clock}시장 이벤트를 분석하라. 유형: {event.type}, 종목: {event.instrument_id}, 거래일: {event.trade_date}, "
            f"데이터 출처: {event.data_source}{' (합성 데이터)' if event.synthetic else ''}, 세부: {details}. "
            f"{request}{references}"
        ),
        priority=rule["priority"],
        dedupe_key=f"event:{event.event_id}",
    )


async def receive_event(
    session: AsyncSession, event: MarketEventIn | ExecutionEventIn, process_synthetic: bool, process_replay: bool = True,
    price_source: str | None = None,
) -> tuple[InboundEvent, bool]:
    """반환: (수신 기록, 중복 여부). price_source(재생 비교의 시세 출처)가 있으면 업무를 만들지 못할 때
    기록하지 않고 Conflict를 낸다."""
    existing = await session.get(InboundEvent, event.event_id)
    if existing is not None:
        return existing, True
    if isinstance(event, ExecutionEventIn):
        record = await execution.handle(session, event)
    else:
        record = await _handle_market(session, event, process_synthetic, process_replay, price_source)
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


async def _handle_market(
    session: AsyncSession, event: MarketEventIn, process_synthetic: bool, process_replay: bool, price_source: str | None = None
) -> InboundEvent:
    record = InboundEvent(
        event_id=event.event_id,
        source_service=event.source_service,
        type=event.type,
        schema_version=event.schema_version,
        instrument_id=event.instrument_id,
        occurred_at=event.occurred_at,
        available_at=event.available_at,
        synthetic=event.synthetic,
        payload={
            **event.payload,
            "trade_date": event.trade_date,
            "data_source": event.data_source,
            "mode": event.mode,
            "replay_run_id": str(event.replay_run_id) if event.replay_run_id else None,
            "as_of": event.as_of.isoformat() if event.as_of else None,
        },
        trace_id=event.trace_id,
        disposition="ignored_type",
    )
    task_data = task_for_event(event)
    if task_data is not None and event.synthetic and not process_synthetic:
        record.disposition = "ignored_synthetic"
    elif task_data is not None and event.mode == "replay" and not process_replay:
        record.disposition = "ignored_replay"
    elif task_data is not None:
        try:
            task, _ = await create_task(
                session, task_data, origin="event", origin_ref=str(event.event_id), trace_id=event.trace_id,
                commit=False,
                run_mode="replay" if event.mode == "replay" else "normal",
                as_of=(event.as_of or event.available_at) if event.mode == "replay" else None,
                # 비교 계좌의 시세 출처로만 분석한다 (공시 이벤트의 출처는 시세 출처가 아니다)
                params={"data_source": price_source} if price_source else None,
            )
            record.task_id = task.id
            record.disposition = "task_created"
        except Conflict as exc:
            if price_source:
                raise
            # 대기 상한 초과 등: 이벤트는 기록하고 업무는 만들지 않는다.
            record.disposition = f"task_rejected: {exc.message}"[:30]
    return record
