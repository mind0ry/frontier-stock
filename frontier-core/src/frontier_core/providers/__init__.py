"""AI 공급자 패키지: 인터페이스(base), MockProvider(mock), 설정에 따른 공급자 선택(get_provider)."""

from frontier_core.config import Settings
from frontier_core.providers.base import AIProvider
from frontier_core.providers.mock import MockProvider


def get_provider(settings: Settings) -> AIProvider:
    if settings.ai_provider == "mock":
        return MockProvider()
    raise ValueError(f"unsupported ai_provider: {settings.ai_provider}")
