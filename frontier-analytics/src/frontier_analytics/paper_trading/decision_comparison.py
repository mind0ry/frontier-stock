"""AI를 포함한 과거 재생 비교 준비: 지수·정량·AI·정량+AI 계좌를 같은 조건으로 만들고, 같은 출처의 일봉에서 재생 이벤트를 뽑는다.

판단과 진행 순서는 core가 맡는다. 여기서는 이벤트를 저장하거나 outbox로 보내지 않으므로 연구용 CSV 시세로도 실제 업무가 생기지 않는다.
이벤트는 일봉에서 감지하는 가격 급변·거래량 급증뿐이다. 뉴스·공시는 판단 자료로만 쓰인다.
"""

import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from frontier_analytics.api.schemas import ReplayDecisionComparisonRequest
from frontier_analytics.errors import Conflict, DomainError
from frontier_analytics.events.detector import DetectedEvent, Thresholds
from frontier_analytics.events.service import SCHEMA_VERSION, detect_stored
from frontier_analytics.paper_trading.models import PaperAccount
from frontier_analytics.paper_trading.replay_comparison import check_inputs
from frontier_analytics.paper_trading.service import create_account
from frontier_analytics.paper_trading.snapshots import MARKET_BENCHMARKS
from frontier_analytics.replay.models import ReplayRun
from frontier_analytics.storage.market_data import query_bars

ROLES = ("index", "quant", "ai", "quant_ai")


def _contract(event: DetectedEvent, run_id: uuid.UUID, synthetic: bool) -> dict[str, Any]:
    """market-event v1. 같은 실행의 같은 이벤트는 항상 같은 event_id를 갖는다."""
    key = f"{event.type}:{event.instrument_id}:{event.trade_date}"
    return {
        "event_id": str(uuid.uuid5(run_id, key)), "schema_version": SCHEMA_VERSION, "source_service": "analytics",
        "type": event.type, "instrument_id": event.instrument_id, "trade_date": event.trade_date.isoformat(),
        "occurred_at": event.occurred_at.isoformat(), "available_at": event.available_at.isoformat(),
        "synthetic": synthetic, "data_source": event.data_source, "payload": event.payload, "trace_id": str(run_id),
        "mode": "replay", "replay_run_id": str(run_id), "as_of": event.available_at.isoformat(),
    }


def prepare(session: Session, request: ReplayDecisionComparisonRequest, thresholds: Thresholds,
            *, allow_synthetic_providers: bool) -> dict[str, Any]:
    run_id = request.comparison_id
    synthetic, start, end, _ = check_inputs(session, request, allow_synthetic_providers=allow_synthetic_providers)
    # 응답을 못 받은 호출자가 다시 불러도 계좌를 한 번만 만든다
    session.execute(select(func.pg_advisory_xact_lock(func.hashtextextended(str(run_id), 0))))

    detected = [event for instrument_id in request.instrument_ids
                for event in detect_stored(session, instrument_id, request.data_source, request.start, request.end, thresholds)
                if start <= event.available_at <= end]
    detected.sort(key=lambda e: (e.available_at, e.instrument_id, e.type))
    if not detected:
        raise DomainError("no price or volume events in this period; AI accounts would have nothing to decide")
    if len(detected) > request.max_events:
        raise DomainError(f"{len(detected)} events exceed max_events {request.max_events}; narrow the period or raise the limit")
    events = [_contract(event, run_id, synthetic) for event in detected]

    benchmark, warnings = MARKET_BENCHMARKS[request.currency], []
    has_index = len(query_bars(session, benchmark, start=request.start, end=request.end, as_of=end,
                               sources=[request.data_source], limit=2)) == 2
    if not has_index:
        warnings.append({"code": "missing_index_bars", "instrument_id": benchmark,
                         "message": f"{request.data_source}에 시장 ETF 일봉이 없어 지수 계좌를 만들지 않았다"})
    plans = {
        "index": ("buy_and_hold", {}, [benchmark], None),
        "quant": (request.strategy, request.params, request.instrument_ids, "quant"),
        "ai": (None, {}, request.instrument_ids, "ai"),
        "quant_ai": (None, {}, request.instrument_ids, "quant_ai"),
    }
    names = {role: f"replay:{run_id}:{role}" for role in ROLES if role != "index" or has_index}
    existing = {a.name: a for a in session.scalars(select(PaperAccount).where(PaperAccount.name.in_(names.values())))}
    run = session.get(ReplayRun, run_id)
    if (run is None) != (not existing):
        raise Conflict(f"replay run {run_id} belongs to another request")
    accounts: dict[str, uuid.UUID | None] = dict.fromkeys(ROLES)
    for role, name in names.items():
        strategy, params, instruments, group = plans[role]
        account = existing.get(name)
        if account is None:
            if run is not None:
                raise Conflict(f"comparison {run_id} was prepared with different data")
            account = create_account(session, name, request.currency, request.initial_cash, synthetic, f"재생 비교 {run_id}",
                                     strategy, params, instruments, request.data_source, group, start, commit=False)
            session.flush()
        elif (account.currency, account.initial_cash, account.strategy, account.strategy_params, account.instrument_ids,
              account.data_source) != (request.currency, request.initial_cash, strategy, params, instruments, request.data_source):
            raise Conflict(f"comparison {run_id} was prepared with a different request")
        accounts[role] = account.id
    if run is None:
        session.add(ReplayRun(
            id=run_id, instrument_ids=request.instrument_ids, start=request.start, end=request.end,
            data_source=request.data_source, status="planned", events_total=len(events),
            timeline=[{"as_of": e["as_of"], "type": e["type"], "instrument_id": e["instrument_id"],
                       "trade_date": e["trade_date"], "event_id": e["event_id"]} for e in events],
            finished_at=datetime.now(timezone.utc)))
    elif (run.start, run.end) != (request.start, request.end):
        raise Conflict(f"comparison {run_id} was prepared with a different period")
    session.commit()
    return {"replay_run_id": run_id, "start_at": start, "end_at": end, "synthetic": synthetic, "accounts": accounts,
            "events": events, "warnings": warnings}
