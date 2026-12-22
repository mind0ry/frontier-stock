"""업무용 참고 자료 조회: memory 서비스에서 관련 문서 청크와, 업무 본문에 언급된 개체의 관계(지식 그래프)를 가져온다.

외부에서 들어온 내용이므로 지시가 아닌 데이터로만 다룬다(builder.py가 구분 표시를 붙인다). 실패해도 업무는 계속한다.
"""

import logging
from typing import Any

from frontier_core.clients.memory import MemoryClient, MemoryClientError, employee_namespaces

logger = logging.getLogger(__name__)

# 문서 청크 하나에서 프롬프트에 넣을 최대 글자 수
MAX_CHUNK_CHARS = 1000


def document_line(hit: dict[str, Any]) -> str:
    content = hit["content"]
    if len(content) > MAX_CHUNK_CHARS:
        content = content[:MAX_CHUNK_CHARS] + "…"
    return f"[문서] {hit['title']} (출처: {hit['source']}, 관측: {hit['observed_at']}): {content}"


def relation_lines(graph: dict[str, Any]) -> list[str]:
    names = {n["id"]: n["name"] for n in graph["nodes"]}
    lines = []
    for edge in graph["edges"]:
        label = "확인됨" if edge["status"] == "confirmed" else "추론, 미확인"
        lines.append(
            f"[관계] {names.get(edge['src_id'], '?')} --{edge['relation']}--> {names.get(edge['dst_id'], '?')} "
            f"({label}, 출처: {edge['source']})"
        )
    return lines


async def fetch_reference_context(
    client: MemoryClient,
    employee_id: str,
    text: str,
    document_limit: int,
    relation_limit: int,
    request_id: str | None = None,
    as_of: str | None = None,
) -> tuple[list[str], dict[str, Any]]:
    """반환: (참고 자료 줄 목록, 업무 결과에 남길 정보). as_of를 주면 그 시점까지 알 수 있었던 자료만 쓴다."""
    namespaces = employee_namespaces(employee_id)
    lines: list[str] = []
    info: dict[str, Any] = {"reference_status": "ok"}
    try:
        if document_limit > 0:
            hits = await client.search_documents(text[:1000], namespaces, document_limit, as_of, request_id)
            lines += [document_line(h) for h in hits]
            info["document_refs"] = [f"{h['document_id']}#{h['seq']}" for h in hits]
        if relation_limit > 0:
            graph = await client.graph_mentions(text, namespaces, relation_limit, as_of, request_id)
            lines += relation_lines(graph)
            info["relation_ids"] = [e["id"] for e in graph["edges"]]
    except MemoryClientError as exc:
        # 먼저 받은 자료는 그대로 쓰고, 일부가 빠졌다는 사실만 남긴다.
        logger.warning("reference context unavailable: %s", exc)
        info["reference_status"] = "unavailable"
    return lines, info
