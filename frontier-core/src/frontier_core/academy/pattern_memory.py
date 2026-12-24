"""조건별 모의 매매 연구(analytics pattern-studies)에서 재확인된 규칙만 회사 공용 기억 후보로 등록한다.

AI가 쓴 글이 아니라 계산 결과이므로 AI 검증 업무는 만들지 않는다. 승격은 CEO 또는 memory:verify 권한 직원이 근거를 보고 한다.
시장은 변하므로 유효 기간을 두고, 지나면 새 연구 결과로 바꾼다.
"""

from datetime import datetime, timedelta
from typing import Any

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from frontier_core.academy.models import MemoryOutbox
from frontier_core.clients.analytics import AnalyticsClient, AnalyticsClientError
from frontier_core.errors import NotFound, UpstreamError

SOURCE = "analytics.pattern-study"
# 검증 전 가정
VALID_FOR = timedelta(days=180)


def candidate(study: dict[str, Any], result: dict[str, Any]) -> dict[str, Any]:
    summary, before, after = study["summary"], result["discovery"], result["holdout"]
    content = (
        f"[모의 매매 연구] {result['statement']}\n"
        f"근거: {summary['start']}~{summary['split_date']} 전 자료에서 찾아({before['events']}건, 평균 {before['mean'] * 100:+.2f}%p) "
        f"{summary['split_date']}~{summary['end']} 자료로 재확인({after['events']}건, 평균 {after['mean'] * 100:+.2f}%p, "
        f"시장 평균보다 나았던 비율 {after['win_rate'] * 100:.0f}%).\n"
        "한계: 과거 평균이며 종목마다 결과가 크게 다르다. 앞으로도 같다는 보장은 없다.")
    observed = datetime.fromisoformat(study["created_at"])
    return {
        "namespace": "shared", "kind": "semantic", "content": content,
        # 합성 시세로 얻은 결과는 dev로 보내 승격되지 않게 한다
        "mode": "dev" if study["synthetic"] else "replay",
        "source": SOURCE, "source_ref": f"pattern-study:{study['id']}", "observed_at": observed.isoformat(),
        "valid_until": (observed + VALID_FOR).isoformat(),
        "metadata": {"study_id": study["id"], "data_source": study["data_source"],
                     **{k: result[k] for k in ("signal", "group", "horizon", "direction", "probability", "net_return",
                                                "discovery", "holdout")}},
    }


async def import_study(session: AsyncSession, analytics: AnalyticsClient, study_id: str, request_id: str | None = None) -> dict[str, int]:
    """재확인된 규칙을 전달 대기열에 넣는다. 같은 연구를 다시 요청해도 한 번만 등록한다."""
    try:
        study = await analytics.get(f"/api/v1/pattern-studies/{study_id}", request_id)
    except AnalyticsClientError as exc:
        raise (NotFound("pattern study not found") if exc.status_code == 404 else UpstreamError(f"analytics unavailable: {exc}")) from exc
    confirmed = [r for r in study["results"] if r["status"] == "confirmed"]
    queued = 0
    for result in confirmed:
        key = f"pattern:{study_id}:{result['signal']}:{result['group']}:{result['horizon']}"
        added = await session.scalar(insert(MemoryOutbox).values(
            payload=candidate(study, result), idempotency_key=key, status="pending", attempts=0,
        ).on_conflict_do_nothing(index_elements=["idempotency_key"]).returning(MemoryOutbox.id))
        queued += added is not None
    await session.commit()
    return {"confirmed": len(confirmed), "queued": queued}
