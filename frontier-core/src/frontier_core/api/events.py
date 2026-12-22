"""이벤트 수신 API: `POST /api/v1/events` (analytics outbox가 호출). 새 이벤트는 202, 중복 이벤트는 200으로 같은 수신 결과를 돌려준다."""

from fastapi import APIRouter, Response, status

from frontier_core.api.deps import SessionDep, SettingsDep
from frontier_core.events.schemas import EventReceipt, MarketEventIn
from frontier_core.events.service import receive_event

router = APIRouter(prefix="/api/v1", tags=["events"])


@router.post("/events", response_model=EventReceipt, status_code=status.HTTP_202_ACCEPTED)
async def post_event(body: MarketEventIn, response: Response, session: SessionDep, settings: SettingsDep):
    record, duplicate = await receive_event(
        session, body, settings.process_synthetic_events, settings.process_replay_events
    )
    if duplicate:
        response.status_code = status.HTTP_200_OK
    receipt = EventReceipt.model_validate(record)
    receipt.duplicate = duplicate
    return receipt
