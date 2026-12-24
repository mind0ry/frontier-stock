"""1분봉 수집: 관심 종목마다 오늘 마지막으로 저장한 분 다음부터 받는다. 한 종목이 실패해도 나머지는 계속 받는다.

장중에 1~2분마다 돌리면 단타 모의 계좌가 따라 움직이고, 장이 끝난 뒤 한 번만 돌려도 그날 것이 모두 쌓여 과거 검증에 쓸 수 있다.
"""

from collections.abc import Sequence
from datetime import datetime, timezone
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from frontier_analytics.collectors.batch import MAX_RECORDED_ISSUES, finish_run, start_run
from frontier_analytics.collectors.models import IngestionRun
from frontier_analytics.providers.base import ProviderError
from frontier_analytics.storage.minute_bars import last_times, store_minutes

KST = ZoneInfo("Asia/Seoul")


def ingest_minute_bars(session: Session, provider: Any, instrument_ids: Sequence[str], now: datetime | None = None) -> IngestionRun:
    now = now or datetime.now(timezone.utc)
    day = now.astimezone(KST).date()
    run = start_run(session, provider, "minute_bars", {"day": day.isoformat(), "instruments": len(instrument_ids)})
    known = last_times(session, provider.info.source, day)
    issues: list[dict] = []
    failed = 0
    for instrument_id in instrument_ids:
        try:
            bars = provider.fetch_minute_bars(instrument_id, day, known.get(instrument_id))
        except (ProviderError, ValueError) as exc:
            failed += 1
            if len(issues) < MAX_RECORDED_ISSUES:
                issues.append({"instrument_id": instrument_id, "error": str(exc)})
            continue
        run.rows_received += len(bars)
        run.rows_stored += store_minutes(session, bars, now)
        # 종목마다 저장해 중간에 멈춰도 받은 것은 남는다
        session.commit()
    run.issues = issues
    if instrument_ids and failed == len(instrument_ids):
        return finish_run(session, run, "failed", issues[0]["error"])
    return finish_run(session, run, "partial" if failed else "succeeded")
