"""AI에 함께 줄 자료 모으기: 업무·대화·회의가 같은 순서로 기억, 시세·재무, 뉴스·공시, 모의계좌, 시장 상태, 문서·관계를 가져온다.

어느 서비스가 멈춰도 진행하고, 빠졌다는 사실은 info에 남긴다. as_of가 있으면 그때까지 알 수 있었던 것만 쓴다.
"""

import asyncio
import logging
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from frontier_core.clients.analytics import AnalyticsClient, AnalyticsClientError
from frontier_core.clients.memory import MemoryClient
from frontier_core.config import Settings
from frontier_core.context.account_context import fetch_account_lines
from frontier_core.context.market_context import (
    MACRO_ROLES,
    SCREENING_KEYWORD,
    fetch_macro_lines,
    fetch_market_lines,
    fetch_news_lines,
    fetch_regime_lines,
    fetch_screening_lines,
    mentioned_instruments,
)
from frontier_core.context.memory_context import fetch_memory_context
from frontier_core.context.reference_context import fetch_reference_context

logger = logging.getLogger(__name__)
# "스크리닝" 요청에 통화별로 붙일 종목 수
SCREENING_LIMIT = 10
NEWS_WORDS = ("공시", "뉴스", "소식", "이슈")
NEWS_PER_INSTRUMENT = 5
NEWS_WITHOUT_INSTRUMENT = 15


@dataclass(frozen=True)
class Limits:
    memories: int = 5
    documents: int = 0
    relations: int = 0
    instruments: int = 0

    @classmethod
    def from_settings(cls, settings: Settings) -> "Limits":
        return cls(settings.task_memory_context_limit, settings.task_document_context_limit,
                   settings.task_relation_context_limit, settings.task_market_context_limit)


@dataclass
class Gathered:
    memories: list[str] = field(default_factory=list)
    references: list[str] = field(default_factory=list)
    info: dict[str, Any] = field(default_factory=lambda: {"memory_status": "disabled"})


async def _find_instruments(client: AnalyticsClient, texts: Sequence[str], limit: int, request_id: str | None) -> list[str]:
    """앞선 글부터 종목을 찾는다. 이번 질문의 종목이 먼저고, 자리가 남으면 이전 질문의 종목을 잇는다."""
    found: list[str] = []
    for text in texts:
        if len(found) >= limit:
            break
        found += [i for i in await client.mentions(text, limit, request_id) if i not in found]
    return found[:limit]


async def _news(client: AnalyticsClient, instruments: list[str], text: str, include_synthetic: bool,
                as_of: datetime | None, request_id: str | None) -> tuple[list[str], dict[str, Any]]:
    targets: list[str | None] = list(instruments)
    limit = NEWS_PER_INSTRUMENT
    if not targets and any(word in text for word in NEWS_WORDS):
        targets, limit = [None], NEWS_WITHOUT_INSTRUMENT
    if not targets:
        return [], {}
    try:
        groups = [await fetch_news_lines(client, t, as_of, include_synthetic, limit, request_id=request_id) for t in targets]
    except (AnalyticsClientError, KeyError, TypeError, ValueError) as exc:
        logger.warning("news context unavailable: %s", exc)
        return [], {"news_status": "unavailable"}
    # 종목이 둘 이상이면 같은 공시가 겹칠 수 있다
    lines = list(dict.fromkeys(line for group in groups for line in group))
    return lines, {"news_status": "ok", "news_count": len(lines)}


async def gather_context(
    text: str,
    employee_id: str,
    role: str,
    memory_client: MemoryClient | None,
    analytics: AnalyticsClient | None,
    limits: Limits,
    include_synthetic: bool,
    request_id: str | None = None,
    as_of: datetime | None = None,
    data_source: str | None = None,
    from_ceo: bool = False,
    earlier: Sequence[str] = (),
    meeting: bool = False,
) -> Gathered:
    """from_ceo=True면 사람이 쓴 글로 보고 종목 이름을 찾고 뉴스·계좌도 붙인다. earlier는 최근 것부터 놓은 이전 질문이다.
    meeting=True면 참석자 역할과 관계없이 시장 상태·경제지표와 계좌 요약을 붙인다."""
    moment = as_of.isoformat() if as_of else None
    out = Gathered()
    if memory_client is not None and limits.memories > 0:
        out.memories, out.info = await fetch_memory_context(
            memory_client, employee_id, text[:1000], limits.memories, request_id=request_id, as_of=moment)

    def add(lines: list[str], info: dict[str, Any]) -> None:
        out.references += lines
        out.info = {**out.info, **info}

    if analytics is not None and limits.instruments > 0:
        instruments = mentioned_instruments(text, limits.instruments)
        reachable = True
        if from_ceo:
            try:
                instruments = await _find_instruments(analytics, [text, *earlier], limits.instruments, request_id)
            except AnalyticsClientError as exc:
                logger.warning("instrument mentions unavailable: %s", exc)
                # 이 기능이 없는 예전 analytics면 종목 ID만으로 계속한다
                reachable = exc.status_code is not None
        if reachable:
            add(*await fetch_market_lines(analytics, instruments, include_synthetic, request_id=request_id,
                                          as_of=moment, data_source=data_source))
        else:
            add([], {"market_status": "unavailable", "market_instruments": []})
        # analytics가 응답하지 않으면 다시 묻지 않는다
        if out.info["market_status"] == "ok":
            extra = []
            if from_ceo:
                extra.append(_news(analytics, instruments, text, include_synthetic, as_of, request_id))
                if as_of is None:
                    extra.append(fetch_account_lines(analytics, text, include_synthetic, request_id, always=meeting))
            if meeting or role in MACRO_ROLES:
                extra += [fetch_regime_lines(analytics, include_synthetic, request_id, moment),
                          fetch_macro_lines(analytics, include_synthetic, request_id, moment)]
            if SCREENING_KEYWORD in text:
                extra.append(fetch_screening_lines(analytics, SCREENING_LIMIT, include_synthetic, request_id, moment))
            for lines, info in await asyncio.gather(*extra):
                add(lines, info)
    # 기억 조회가 이미 실패했으면 같은 서비스에 다시 묻지 않는다
    if memory_client is not None and (limits.documents > 0 or limits.relations > 0) and out.info["memory_status"] != "unavailable":
        add(*await fetch_reference_context(memory_client, employee_id, text, limits.documents, limits.relations,
                                           request_id=request_id, as_of=moment))
    return out
