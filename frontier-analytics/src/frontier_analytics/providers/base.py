"""시장 데이터 공급자 인터페이스와 공급자 메타데이터(ProviderInfo).

실시간·과거·replay·fixture 공급자는 모두 같은 인터페이스를 구현하고 normalization.bars.DailyBar를 반환한다.
ProviderInfo의 이용 조건 항목은 공식 문서로 확인한 뒤에만 verified=True로 바꾼다.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from typing import Protocol

from frontier_analytics.instruments.schemas import InstrumentUpsert
from frontier_analytics.normalization.bars import DailyBar


@dataclass(frozen=True)
class ProviderInfo:
    name: str
    description: str
    markets: tuple[str, ...]
    datasets: tuple[str, ...]
    # 합성(가짜) 데이터 여부. True인 공급자의 데이터는 실제 분석·학습에 쓰지 않는다.
    synthetic: bool
    requires_api_key: bool
    delay: str
    rate_limit: str
    storage_allowed: str
    automated_trading_allowed: str
    # 위 이용 조건을 공식 문서로 확인했는지 여부
    verified: bool
    notes: str = ""


class ProviderError(Exception):
    pass


class MarketDataProvider(Protocol):
    info: ProviderInfo

    def list_instruments(self) -> Sequence[InstrumentUpsert]: ...

    def fetch_daily_bars(self, instrument_id: str, start: date, end: date) -> Sequence[DailyBar]: ...
