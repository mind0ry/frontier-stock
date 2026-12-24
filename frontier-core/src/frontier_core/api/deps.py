"""API 공통 의존성: DB 세션, 설정, AI 공급자, memory 클라이언트(앱 수명 동안 1개), 대화·회의용 자료 모으기, 요청 ID."""

from dataclasses import replace
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from frontier_core.clients.memory import MemoryClient
from frontier_core.config import Settings, get_settings
from frontier_core.context.gather import Gathered, Limits, gather_context
from frontier_core.db import get_session
from frontier_core.providers import get_provider
from frontier_core.providers.base import AIProvider

SessionDep = Annotated[AsyncSession, Depends(get_session)]
SettingsDep = Annotated[Settings, Depends(get_settings)]


def provider_dep(settings: SettingsDep) -> AIProvider:
    return get_provider(settings)


def memory_client_dep(request: Request, settings: SettingsDep) -> MemoryClient | None:
    if not settings.memory_context_enabled:
        return None
    return getattr(request.app.state, "memory_client", None)


def request_id_dep(request: Request) -> str:
    return request.state.request_id


class ContextSource:
    """대화·회의에 붙일 자료를 모은다."""

    def __init__(self, request: Request, settings: SettingsDep):
        self._memory = memory_client_dep(request, settings)
        self._analytics = request.app.state.analytics_client
        self._settings = settings
        self._request_id = request.state.request_id

    async def __call__(self, text: str, employee_id: str, role: str, earlier: list[str] | None = None, meeting: bool = False) -> Gathered:
        limits = replace(Limits.from_settings(self._settings), memories=self._settings.memory_context_limit)
        return await gather_context(
            text, employee_id, role, self._memory, self._analytics, limits, self._settings.allow_synthetic_market_data,
            request_id=self._request_id, from_ceo=True, earlier=earlier or [], meeting=meeting)


ContextDep = Annotated[ContextSource, Depends()]
ProviderDep = Annotated[AIProvider, Depends(provider_dep)]
MemoryClientDep = Annotated[MemoryClient | None, Depends(memory_client_dep)]
RequestIdDep = Annotated[str, Depends(request_id_dep)]
