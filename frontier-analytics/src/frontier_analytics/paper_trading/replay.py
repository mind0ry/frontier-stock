"""과거 재생 전용 모의 계좌: 가상 시계를 앞으로만 움직이며 그 시점까지 알 수 있었던 일봉으로 체결·전략 실행·평가액 기록을 한다.

시계는 평일 한국 시간 TICK마다 멈춰 하루치 처리(대기 주문 체결 → 전략 실행 → 평가액)를 하고 저장한다. 중간에 끊겨도 이어서 진행한다.
이미 지나간 장에 주문을 끼워 넣을 수 없다. 단, 다음에 열릴 장이 같으면 주문이 도착한 순서는 상관없다.
배당은 자료를 등록한 시각 이후에만 알 수 있었던 것으로 보므로, 나중에 등록한 과거 배당은 반영되지 않는다.
"""

import uuid
from collections.abc import Iterator
from datetime import datetime, time, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from frontier_analytics.backtest.engine import CostModel
from frontier_analytics.errors import Conflict, DomainError, NotFound
from frontier_analytics.instruments.calendar import next_open_day
from frontier_analytics.paper_trading.models import PaperAccount, PaperOrder
from frontier_analytics.paper_trading.service import OrderRequest, apply_corporate_actions, place_order
from frontier_analytics.paper_trading.snapshots import LOCAL_TZ, take_snapshot
from frontier_analytics.paper_trading.strategy_runner import run_strategy

# 국내 일봉이 나온 뒤이고 미국 장이 열리기 전인 시각
TICK = time(20, 0)
# 요청 하나로 움직일 수 있는 최대 기간
MAX_ADVANCE = timedelta(days=400)


def _ticks(start: datetime, end: datetime) -> Iterator[datetime]:
    day = start.astimezone(LOCAL_TZ).date()
    while (tick := datetime.combine(day, TICK, LOCAL_TZ)) <= end:
        if tick > start and day.weekday() < 5:
            yield tick.astimezone(timezone.utc)
        day += timedelta(days=1)


def _lock(session: Session, account_id: uuid.UUID) -> PaperAccount:
    account = session.get(PaperAccount, account_id, with_for_update=True, populate_existing=True)
    if account is None:
        raise NotFound(f"paper account {account_id} not found")
    if account.replay_clock is None:
        raise DomainError("not a replay account")
    return account


def advance(session: Session, account_id: uuid.UUID, to: datetime, costs: CostModel,
            synthetic_sources: tuple[str, ...]) -> PaperAccount:
    """가상 시계를 to까지 움직인다. 이미 지난 시각이면 아무것도 하지 않는다. 하루 단위로 커밋한다."""
    if to > datetime.now(timezone.utc):
        raise DomainError("replay clock cannot pass the current time")
    account = _lock(session, account_id)
    if to - account.replay_clock > MAX_ADVANCE:
        raise DomainError(f"advance at most {MAX_ADVANCE.days} days at a time (clock is {account.replay_clock.isoformat()})")
    for tick in _ticks(account.replay_clock, to):
        # 하루를 저장하면 잠금이 풀리므로 다시 잠그고 다른 요청이 먼저 진행했는지 확인한다
        account = _lock(session, account_id)
        if account.replay_clock >= tick:
            continue
        if account.strategy:
            run_strategy(session, account_id, costs, synthetic_sources, tick)
            account = _lock(session, account_id)
        take_snapshot(session, account, synthetic_sources, tick)
        account.replay_clock = max(account.replay_clock, tick)
        session.commit()
    account = _lock(session, account_id)
    if to > account.replay_clock:
        apply_corporate_actions(session, account, synthetic_sources, to, commit=False)
        account.replay_clock = to
    session.commit()
    return account


def place_replay_order(session: Session, req: OrderRequest, costs: CostModel, synthetic_sources: tuple[str, ...],
                       idempotency_key: str | None = None) -> tuple[PaperOrder, bool]:
    """시계를 주문 시각까지 움직인 뒤 다음 장 시가 주문을 접수한다."""
    known = idempotency_key and session.scalar(
        select(PaperOrder.id).where(PaperOrder.idempotency_key == idempotency_key))
    if not known:
        account = advance(session, req.account_id, req.as_of, costs, synthetic_sources)
        if next_open_day(account.currency, req.as_of) != next_open_day(account.currency, account.replay_clock):
            raise Conflict(f"replay clock already passed this order: clock {account.replay_clock.isoformat()}, "
                           f"order {req.as_of.isoformat()}")
    return place_order(session, req, costs, synthetic_sources, idempotency_key)
