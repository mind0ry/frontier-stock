"""공급자 레지스트리: 사용 가능한 공급자 목록과 이름으로 인스턴스 얻기. 새 공급자는 아래 절차로 추가한다.

실제 공급자 추가 절차: 이용 조건(무료 한도·지연·저장/재배포·자동매매 허용) 확인 → ProviderInfo 작성 → 어댑터 구현 → 등록.
유료 플랜 도입은 사용자 승인이 필요하다.
"""

from typing import Any

from frontier_analytics.config import Settings
from frontier_analytics.errors import Conflict, DomainError, NotFound
from frontier_analytics.providers.base import ProviderInfo
from frontier_analytics.providers.data_go_kr import INFO as DATA_GO_KR_INFO
from frontier_analytics.providers.data_go_kr import DataGoKrProvider
from frontier_analytics.providers.ecos import INFO as ECOS_INFO
from frontier_analytics.providers.ecos import EcosProvider
from frontier_analytics.providers.fixture import INFO as FIXTURE_INFO
from frontier_analytics.providers.fixture import SOURCE as FIXTURE_SOURCE
from frontier_analytics.providers.fixture import FixtureProvider
from frontier_analytics.providers.fred import INFO as FRED_INFO
from frontier_analytics.providers.fred import FredProvider
from frontier_analytics.providers.kis import INFO as KIS_INFO
from frontier_analytics.providers.kis import KisProvider
from frontier_analytics.providers.opendart import INFO as DART_INFO
from frontier_analytics.providers.opendart import OpenDartProvider
from frontier_analytics.providers.rss import INFO as RSS_INFO
from frontier_analytics.providers.rss import RssProvider, parse_feeds
from frontier_analytics.providers.sec_edgar import INFO as SEC_INFO
from frontier_analytics.providers.sec_edgar import SecEdgarProvider

# 합성(가짜) 데이터의 source 값: 기본 조회·분석에서 제외한다
SYNTHETIC_SOURCES: tuple[str, ...] = (FIXTURE_SOURCE,)

# 구현된 실제 공급자
REAL_PROVIDERS: dict[str, ProviderInfo] = {"kis": KIS_INFO, "opendart": DART_INFO, "rss": RSS_INFO, "sec_edgar": SEC_INFO,
                                           "ecos": ECOS_INFO,
                                             "fred": FRED_INFO, "data_go_kr": DATA_GO_KR_INFO}


def list_providers() -> list[tuple[ProviderInfo, bool]]:
    """반환: (공급자 정보, 구현 여부) 목록. 지금은 등록된 공급자가 모두 구현돼 있다."""
    return [(info, True) for info in (FIXTURE_INFO, *REAL_PROVIDERS.values())]


def is_configured(name: str, settings: Settings) -> bool:
    """지금 설정으로 호출할 수 있는지 (키가 있는지만 본다. 키가 맞는지는 check_providers로 확인)."""
    return {
        "fixture": settings.allow_synthetic_providers,
        "kis": bool(settings.kis_app_key.get_secret_value() and settings.kis_app_secret.get_secret_value()),
        "opendart": bool(settings.opendart_api_key.get_secret_value()),
        "data_go_kr": bool(settings.data_go_kr_api_key.get_secret_value()),
        "rss": bool(settings.news_rss_feeds),
        "ecos": bool(settings.ecos_api_key.get_secret_value()),
        "fred": bool(settings.fred_api_key.get_secret_value()),
        "sec_edgar": "@" in settings.sec_user_agent and settings.sec_user_agent.isascii(),
    }.get(name, False)


def get_provider(name: str, settings: Settings, dataset: str, *, include_share_counts: bool = True) -> Any:
    """dataset(instruments | daily_bars | news | financials | macro)을 제공하는 공급자. 자료 종류별 인터페이스는 base.py."""
    info = FIXTURE_INFO if name == "fixture" else REAL_PROVIDERS.get(name)
    if info is None:
        raise NotFound(f"provider {name} is not implemented")
    if dataset not in info.datasets:
        raise DomainError(f"provider {name} does not provide {dataset}")
    if not is_configured(name, settings):
        if info.synthetic:
            raise Conflict(f"synthetic provider {name} is disabled (ALLOW_SYNTHETIC_PROVIDERS=false)")
        raise Conflict(f"provider {name} is not configured: {info.notes}")
    if name == "kis":
        return KisProvider(settings.kis_app_key.get_secret_value(), settings.kis_app_secret.get_secret_value(),
                           settings.kis_env)
    if name == "opendart":
        return OpenDartProvider(settings.opendart_api_key.get_secret_value(), include_share_counts=include_share_counts)
    if name == "data_go_kr":
        return DataGoKrProvider(settings.data_go_kr_api_key.get_secret_value())
    if name == "ecos":
        return EcosProvider(settings.ecos_api_key.get_secret_value())
    if name == "fred":
        return FredProvider(settings.fred_api_key.get_secret_value())
    if name == "sec_edgar":
        return SecEdgarProvider(settings.sec_user_agent)
    if name == "rss":
        try:
            return RssProvider(parse_feeds(settings.news_rss_feeds))
        except ValueError as exc:
            raise DomainError(str(exc)) from exc
    return FixtureProvider()
