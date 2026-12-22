"""경제지표 API: 지표별 최신 값과 변화(`GET /api/v1/macro`). 수집은 작업 큐(kind=ingest_macro)로 실행한다."""

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from frontier_analytics.api.schemas import MacroOut
from frontier_analytics.db import get_session
from frontier_analytics.errors import DomainError, to_http
from frontier_analytics.macro.service import latest
from frontier_analytics.providers.registry import SYNTHETIC_SOURCES

router = APIRouter(prefix="/api/v1/macro", tags=["macro"])


@router.get("", response_model=list[MacroOut])
def macro(
    session: Annotated[Session, Depends(get_session)],
    as_of: Annotated[datetime | None, Query(description="이 시각까지 발표된 값만 (timezone 필수)")] = None,
    include_synthetic: bool = False,
):
    if as_of is not None and as_of.tzinfo is None:
        raise to_http(DomainError("as_of must include timezone"))
    return latest(session, as_of, SYNTHETIC_SOURCES, include_synthetic)
