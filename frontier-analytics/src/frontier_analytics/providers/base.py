"""시장 데이터 공급자 인터페이스와 공급자 메타데이터(ProviderInfo).

실시간·과거·replay·fixture 공급자는 모두 같은 인터페이스를 구현하고 normalization.bars.DailyBar를 반환한다.
ProviderInfo의 이용 조건 항목은 공식 문서로 확인한 뒤에만 verified=True로 바꾼다.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from typing import Protocol

from frontier_analytics.fundamentals.models import FinancialReport
from frontier_analytics.instruments.schemas import InstrumentUpsert
from frontier_analytics.macro.models import MacroPoint
from frontier_analytics.normalization.bars import DailyBar
from frontier_analytics.normalization.news import NewsRecord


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
    # 이 공급자가 만드는 일봉의 source 값 (미구현 후보는 빈 값)
    source: str = ""


class ProviderError(Exception):
    pass


class MarketDataProvider(Protocol):
    """fetch_daily_bars는 원주가를 준다. 수정주가도 주는 공급자는 fetch_adjusted_closes(종목, 시작, 끝) -> {날짜: 종가}를 추가한다."""

    info: ProviderInfo

    def list_instruments(self) -> Sequence[InstrumentUpsert]: ...

    def fetch_daily_bars(self, instrument_id: str, start: date, end: date) -> Sequence[DailyBar]: ...


class NewsProvider(Protocol):
    """뉴스·공시 공급자. start·end는 발표일(한국 시간) 범위다.

    watch는 관심 종목 ID. 회사별로만 조회할 수 있는 공급자가 쓰고, 나머지는 무시한다.
    """

    info: ProviderInfo

    def fetch_news(self, start: date, end: date, watch: Sequence[str] = ()) -> Sequence[NewsRecord]: ...


class FinancialsProvider(Protocol):
    """정기보고서의 주요 계정. since 이후에 끝난 결산 기간의 보고서를 준다. 일부 종목만 실패하면 warnings에 남긴다."""

    info: ProviderInfo

    def fetch_financials(self, instrument_ids: Sequence[str], since: date) -> Sequence[FinancialReport]: ...


class MacroProvider(Protocol):
    """경제지표 관측값. 지표 ID는 macro.models.SERIES에 정의한 것만 쓴다."""

    info: ProviderInfo

    def fetch_macro(self, start: date, end: date) -> Sequence[MacroPoint]: ...
