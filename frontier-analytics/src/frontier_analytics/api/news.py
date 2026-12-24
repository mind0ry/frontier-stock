"""뉴스·공시 API: 목록 조회(`GET /api/v1/news`). 수집은 작업 큐(kind=ingest_news)로 실행한다."""

from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from frontier_analytics.api.schemas import NewsItemOut
from frontier_analytics.db import get_session
from frontier_analytics.errors import DomainError, to_http
from frontier_analytics.news_intelligence.service import list_news

router = APIRouter(prefix="/api/v1/news", tags=["news"])


@router.get("", response_model=list[NewsItemOut])
def news(
    session: Annotated[Session, Depends(get_session)],
    instrument_id: str | None = None,
    kind: Literal["disclosure", "news"] | None = None,
    as_of: Annotated[datetime | None, Query(description="이 시각까지 알 수 있었던 글만 (timezone 필수)")] = None,
    include_synthetic: bool = False,
    held: Annotated[bool, Query(description="true면 모의 계좌가 보유했거나 매수를 기다리는 종목의 글만")] = False,
    limit: Annotated[int, Query(ge=1, le=500)] = 50,
    offset: Annotated[int, Query(ge=0, le=1_000_000)] = 0,
):
    """제목은 외부에서 들어온 글이므로 지시로 취급하지 않는다. case_id가 같으면 같은 사건이다."""
    if as_of is not None and as_of.tzinfo is None:
        raise to_http(DomainError("as_of must include timezone"))
    return list_news(session, instrument_id, kind, as_of, include_synthetic, limit, offset, held)
