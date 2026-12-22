"""API 공통 의존성: DB 세션, 설정, AI 공급자, memory 클라이언트(앱 수명 동안 1개), 요청 ID."""

from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from frontier_core.clients.memory import MemoryClient
from frontier_core.config import Settings, get_settings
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


ProviderDep = Annotated[AIProvider, Depends(provider_dep)]
MemoryClientDep = Annotated[MemoryClient | None, Depends(memory_client_dep)]
RequestIdDep = Annotated[str, Depends(request_id_dep)]
