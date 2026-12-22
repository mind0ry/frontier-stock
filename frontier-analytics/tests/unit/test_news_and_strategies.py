"""뉴스 규칙(유사도·종목 찾기·공시 분류·이벤트 조건)과 추가 전략(모멘텀·평균회귀) 단위 테스트."""

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import pytest

from frontier_analytics.news_intelligence.rules import disclosure_category, find_instruments, same_story
from frontier_analytics.news_intelligence.service import is_event, link
from frontier_analytics.normalization.news import NewsRecord
from frontier_analytics.providers.fixture import FixtureProvider
from frontier_analytics.strategy_engine.base import MAX_HISTORY, Bar, MeanReversion, Momentum, build_strategy

NOW = datetime(2026, 12, 22, 5, tzinfo=timezone.utc)
D = Decimal


def test_same_story():
    a = "[단독] 삼성전자, 테슬라와 23조 규모 파운드리 공급계약 체결"
    assert same_story("news", a, "삼성전자 테슬라와 23조 파운드리 공급계약 체결")
    assert not same_story("news", a, "삼성전자 3분기 영업이익 시장 기대치 상회")
    original = "삼성전자 주요사항보고서(자기주식취득결정)"
    assert same_story("disclosure", "삼성전자 [기재정정]주요사항보고서(자기주식취득결정)", original)
    assert not same_story("disclosure", original, original)


def test_find_instruments():
    names = [("삼성전자", "A"), ("삼성전자우", "B"), ("대상", "C"), ("카카오", "D"), ("NAVER", "E")]
    assert find_instruments("삼성전자가 카카오와 협력, 대상 확대", names) == ["A", "D"]
    assert find_instruments("삼성전자우 급등", names) == ["B"]
    assert find_instruments("NAVERX 신삼성전자", names) == []


def test_disclosure_category():
    assert disclosure_category("가 단일판매ㆍ공급계약 체결") == "contract"
    assert disclosure_category("가 주요사항보고서(유상증자결정)") == "capital"
    assert disclosure_category("가 임원ㆍ주요주주특정증권등소유상황보고서") is None


def _record(**extra):
    values = dict(kind="news", source="t", external_id="1", title="삼성전자 소식", url="u", publisher="p",
                  published_at=NOW, available_at=NOW, observed_at=NOW)
    return NewsRecord(**{**values, **extra})


def test_event_rules_and_linking():
    assert is_event(_record(), None, True, NOW)
    assert not is_event(_record(), None, False, NOW)
    assert not is_event(_record(published_at=NOW - timedelta(days=4)), None, True, NOW)
    assert not is_event(_record(kind="disclosure"), None, True, NOW)
    assert is_event(_record(kind="disclosure"), "earnings", True, NOW)
    listings = {("XKRX", "005930"): "A"}
    assert link(_record(listing=("XKRX", "005930")), listings, []) == ["A"]
    assert link(_record(listing=("XKRX", "999999")), listings, [("삼성전자", "A")]) == []


def test_fixture_news_cluster():
    records = FixtureProvider(observed_at=NOW).fetch_news(date(2026, 12, 19), date(2026, 12, 21))
    assert len(records) == 3 and same_story("news", records[1].title, records[2].title)


def _bars(closes):
    return [Bar(f"{i}", D(c), D(c), D(c), D(c), 1) for i, c in enumerate(closes)]


def test_momentum_skips_recent_days():
    strategy = Momentum(lookback=3, skip=1)
    assert strategy.target_weight(_bars([10, 11, 12, 13, 1])) == 1
    assert strategy.target_weight(_bars([13, 12, 11, 10, 99])) == 0
    assert strategy.target_weight(_bars([10, 11, 12, 13])) == 0


def test_mean_reversion_entry_exit_and_history_independence():
    strategy = MeanReversion(window=5, entry_z=1.5, max_hold=3)
    flat = [100, 101, 100, 101, 100]
    assert strategy.target_weight(_bars(flat + [80])) == 1
    assert strategy.target_weight(_bars(flat + [80, 85])) == 1  # 아직 평균 아래: 보유 유지
    assert strategy.target_weight(_bars(flat + [80, 110])) == 0  # 평균 회복
    assert strategy.target_weight(_bars(flat + [80, 85, 84, 83])) == 0  # 보유 기간 만료
    closes = [100 + (i * 37) % 23 for i in range(60)]
    assert all(strategy.target_weight(_bars(closes[:n])) == strategy.target_weight(_bars(closes[n - 8 : n])) for n in range(8, 60))


def test_strategy_params_validated():
    for name, params in (("momentum", {"lookback": MAX_HISTORY}), ("mean_reversion", {"entry_z": 0}), ("mean_reversion", {"window": 1})):
        with pytest.raises(ValueError):
            build_strategy(name, params)
