"""공급자 레지스트리: 사용 가능한 공급자 목록과 이름으로 인스턴스 얻기. 실제 공급자 후보는 미구현·미검증 상태로 함께 기록한다.

실제 공급자 추가 절차: 이용 조건(무료 한도·지연·저장/재배포·자동매매 허용) 확인 → ProviderInfo 작성 → 어댑터 구현 → 등록.
유료 플랜 도입은 사용자 승인이 필요하다.
"""

from frontier_analytics.config import Settings
from frontier_analytics.errors import Conflict, NotFound
from frontier_analytics.providers.base import MarketDataProvider, ProviderInfo
from frontier_analytics.providers.fixture import INFO as FIXTURE_INFO
from frontier_analytics.providers.fixture import SOURCE as FIXTURE_SOURCE
from frontier_analytics.providers.fixture import FixtureProvider

_UNVERIFIED = "미확인"


def _candidate(name: str, description: str, markets: tuple[str, ...], datasets: tuple[str, ...]) -> ProviderInfo:
    return ProviderInfo(
        name=name,
        description=description,
        markets=markets,
        datasets=datasets,
        synthetic=False,
        requires_api_key=True,
        delay=_UNVERIFIED,
        rate_limit=_UNVERIFIED,
        storage_allowed=_UNVERIFIED,
        automated_trading_allowed=_UNVERIFIED,
        verified=False,
        notes="어댑터 미구현. 이용 조건 확인 필요 (MASTER_PROMPT §5)",
    )


# 합성 데이터 출처 이름. 조회 시 기본으로 제외해 실제 데이터와 섞이지 않게 한다.
SYNTHETIC_SOURCES: tuple[str, ...] = (FIXTURE_SOURCE,)

# 구현된 공급자 (이름 → 생성 함수)
_IMPLEMENTED = {"fixture": FixtureProvider}

# 검토 대상 실제 공급자 (아직 사용 불가)
CANDIDATES: tuple[ProviderInfo, ...] = (
    _candidate("kis", "한국투자증권 Open API (국내·미국 시세)", ("KR", "US"), ("instruments", "daily_bars", "realtime")),
    _candidate("opendart", "OpenDART 전자공시", ("KR",), ("disclosures", "financials")),
    _candidate("sec_edgar", "SEC EDGAR 공시", ("US",), ("disclosures", "financials")),
    _candidate("fred", "FRED 경제지표", ("US",), ("macro",)),
    _candidate("ecos", "한국은행 ECOS 경제지표", ("KR",), ("macro",)),
)


def list_providers() -> list[tuple[ProviderInfo, bool]]:
    """반환: (공급자 정보, 구현 여부) 목록."""
    return [(FIXTURE_INFO, True)] + [(info, False) for info in CANDIDATES]


def get_provider(name: str, settings: Settings) -> MarketDataProvider:
    factory = _IMPLEMENTED.get(name)
    if factory is None:
        raise NotFound(f"provider {name} is not implemented")
    provider = factory()
    if provider.info.synthetic and not settings.allow_synthetic_providers:
        raise Conflict(f"synthetic provider {name} is disabled (ALLOW_SYNTHETIC_PROVIDERS=false)")
    return provider
