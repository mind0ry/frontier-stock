"""대화용 기억 컨텍스트 조회: memory 서비스에서 직원 관련 검증된 기억을 검색한다.
실패해도 대화는 계속되도록 빈 결과와 상태 정보를 돌려준다."""

import logging
from typing import Any

from frontier_core.clients.memory import MemoryClient, MemoryClientError, employee_namespaces

logger = logging.getLogger(__name__)


async def fetch_memory_context(
    client: MemoryClient | None,
    employee_id: str,
    query: str,
    limit: int,
    request_id: str | None = None,
    as_of: str | None = None,
) -> tuple[list[str], dict[str, Any]]:
    """반환: (프롬프트에 넣을 기억 문장 목록, 응답 usage에 남길 정보). as_of를 주면 그 시점까지의 기억만 쓴다(시점 제한 RAG)."""
    if client is None:
        return [], {"memory_status": "disabled"}
    try:
        hits = await client.search(
            query, employee_namespaces(employee_id), limit=limit, as_of=as_of, request_id=request_id
        )
    except MemoryClientError as exc:
        # 기억 서비스 장애가 대화를 막지 않는다. 장애 사실은 메시지 usage에 남긴다.
        logger.warning("memory context unavailable: %s", exc)
        return [], {"memory_status": "unavailable"}
    lines = [f"{h.content} (출처: {h.source}, 관측: {h.observed_at})" for h in hits]
    return lines, {"memory_status": "ok", "memory_hits": len(hits), "memory_ids": [h.id for h in hits]}
