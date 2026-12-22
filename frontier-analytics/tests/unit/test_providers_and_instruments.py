"""공급자·종목 단위 테스트: fixture 결정성·주말 제외·품질 통과·시점 규칙, 레지스트리 합성 차단, 종목 ID·통화 규칙, 실거래 플래그 차단."""

from datetime import date, datetime, timezone

import pytest
from pydantic import ValidationError

from frontier_analytics.config import Settings
from frontier_analytics.data_quality.bars import check_series
from frontier_analytics.errors import Conflict, DomainError, NotFound
from frontier_analytics.instruments.schemas import InstrumentUpsert, make_instrument_id
from frontier_analytics.providers.fixture import SOURCE, FixtureProvider
from frontier_analytics.providers.registry import SYNTHETIC_SOURCES, get_provider, list_providers

OBSERVED = datetime(2026, 12, 20, tzinfo=timezone.utc)


def test_fixture_is_deterministic_and_skips_weekends():
    provider = FixtureProvider(observed_at=OBSERVED)
    a = provider.fetch_daily_bars("XKRX:005930", date(2026, 11, 2), date(2026, 11, 13))
    b = provider.fetch_daily_bars("XKRX:005930", date(2026, 11, 9), date(2026, 11, 13))
    assert len(a) == 10 and all(bar.trade_date.weekday() < 5 for bar in a)
    # 조회 시작일이 달라도 같은 날짜의 값은 같다.
    assert a[5:] == list(b)
    assert all(bar.source == SOURCE and bar.currency == "KRW" for bar in a)


def test_fixture_bars_pass_quality_errors():
    bars = FixtureProvider(observed_at=OBSERVED).fetch_daily_bars("XNAS:NVDA", date(2025, 1, 1), date(2025, 12, 31))
    assert bars
    assert not [i for i in check_series(bars) if i.severity == "error"]
    assert all(bar.available_at.date() >= bar.trade_date for bar in bars)


def test_fixture_instruments_valid():
    ids = [i.instrument_id for i in FixtureProvider().list_instruments()]
    assert "XKRX:005930" in ids and "XNAS:AAPL" in ids


def test_registry_blocks_synthetic_when_disabled():
    assert SOURCE in SYNTHETIC_SOURCES
    with pytest.raises(Conflict):
        get_provider("fixture", Settings(allow_synthetic_providers=False), "daily_bars")
    with pytest.raises(NotFound):
        get_provider("nope", Settings(), "daily_bars")
    with pytest.raises(Conflict):
        get_provider("kis", Settings(), "daily_bars")
    with pytest.raises(DomainError):
        get_provider("opendart", Settings(opendart_api_key="k"), "daily_bars")
    names = {info.name: implemented for info, implemented in list_providers()}
    assert names["fixture"] is True and names["kis"] is True and names["fred"] is True


def test_instrument_id_and_currency_rules():
    assert make_instrument_id("XNAS", "aapl") == "XNAS:AAPL"
    record = InstrumentUpsert(exchange="XKRX", symbol="005930", name="삼성전자", source="test")
    assert record.currency == "KRW" and record.instrument_id == "XKRX:005930"
    with pytest.raises(ValidationError):
        InstrumentUpsert(exchange="XKRX", symbol="005930", name="삼성전자", currency="USD", source="test")


def test_live_trading_cannot_be_enabled():
    with pytest.raises(ValidationError):
        Settings(live_trading_enabled=True)
