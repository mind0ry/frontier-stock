"""뉴스 규칙(유사도·종목 찾기·공시 분류·이벤트 조건)과 추가 전략(모멘텀·평균회귀) 단위 테스트."""

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import pytest

from frontier_analytics.api.schemas import NewsIngestRequest
from frontier_analytics.backtest.engine import run_backtest
from frontier_analytics.backtest.portfolio import run_portfolio_backtest
from frontier_analytics.news_intelligence.rules import capital_detail, disclosure_category, find_instruments, is_paid_capital_decision, same_story
from frontier_analytics.news_intelligence.service import is_event, link
from frontier_analytics.normalization.news import NewsRecord
from frontier_analytics.providers.fixture import FixtureProvider
from frontier_analytics.strategy_engine.base import DISCLOSURE_TZ, MAX_HISTORY, Bar, CapitalRaisePause, MeanReversion, Momentum, build_strategy, signal_weight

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


def test_capital_disclosure_details_and_trigger():
    for title, expected, trigger in (
        ("유상증자 결정", "paid_capital_increase", True),
        ("유ㆍ무상증자결정", "paid_capital_increase", True),
        ("[기재정정]유상증자결정", "paid_capital_increase", False),
        ("[첨부추가]유상증자결정", "paid_capital_increase", False),
        ("[철회]유상증자결정", "paid_capital_increase", False),
        ("유상증자결정 철회", "paid_capital_increase", False),
        ("유상증자 최종발행가액 결정", "paid_capital_increase", False),
        ("유상증자결정(자회사의 주요경영사항) (제3자배정)", "paid_capital_increase", False),
        ("유상증자결정(종속회사의주요경영사항)", "paid_capital_increase", False),
        ("무상증자결정", "bonus_issue", False),
        ("자기주식취득결정", "treasury_share_acquisition", False),
        ("자기주식처분결정", "treasury_share_disposal", False),
    ):
        assert capital_detail(f"회사 주요사항보고서({title})") == expected
        assert is_paid_capital_decision(f"회사 주요사항보고서({title})") is trigger


def test_news_request_keeps_legacy_params_for_idempotency():
    assert NewsIngestRequest(provider="opendart").model_dump(mode="json") == {
        "provider": "opendart", "lookback_days": 1, "instrument_ids": [],
    }
    for params in ({"start": "2025-01-01"}, {"start": "2025-02-01", "end": "2025-01-01"},
                   {"start": "2024-01-01", "end": "2025-01-01"}):
        with pytest.raises(ValueError):
            NewsIngestRequest(provider="opendart", **params)
    with pytest.raises(ValueError):
        NewsIngestRequest(provider="rss", start=date(2025, 1, 1), end=date(2025, 1, 2))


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
    for days in (0, 91, True, "5", 1.5):
        with pytest.raises(ValueError):
            build_strategy("capital_raise_pause", {"pause_days": days})


def test_capital_raise_pause_cutoff_and_expiry():
    strategy = CapitalRaisePause(pause_days=2)
    bars = [Bar(f"2025-02-0{day}", D(10), D(10), D(10), D(10), 1000,
                datetime(2025, 2, day, 18, tzinfo=DISCLOSURE_TZ)) for day in range(3, 8)]
    filing = datetime(2025, 2, 3, 18, 1, tzinfo=DISCLOSURE_TZ)
    future = datetime(2025, 2, 7, 18, 1, tzinfo=DISCLOSURE_TZ)
    assert [signal_weight(strategy, [bar], (filing, future)) for bar in bars] == [1, None, 1, 1, 1]
    assert signal_weight(strategy, bars[:1], (bars[0].available_at,)) is None
    result = run_backtest(bars, strategy, D(1000), disclosures=(filing, future))
    assert [(t.trade_date, t.side) for t in result.trades] == [("2025-02-04", "buy")]
    # 리밸런싱 사이에 새 공시를 알면 잔량 주문만 멈추고 이미 보유한 수량은 유지한다.
    small_bars = [Bar(bar.trade_date, bar.open, bar.high, bar.low, bar.close, 10, bar.available_at) for bar in bars]
    result = run_portfolio_backtest({"A": small_bars}, strategy, D(1000), rebalance_every=4,
                                    disclosures={"A": (filing,)})
    assert [(t["date"], t["side"]) for t in result["trades"]] == [("2025-02-04", "buy")]
    assert result["final_positions"] == {"A": 1}


@pytest.mark.parametrize("name,params", [
    ("buy_and_hold", {}), ("sma_cross", {"short_window": 2, "long_window": 4}),
    ("momentum", {"lookback": 3, "skip": 1}), ("mean_reversion", {"window": 3, "max_hold": 2}),
])
def test_existing_strategies_ignore_disclosure_history(name, params):
    bars = _bars([10, 11, 13, 22, 9, 19, 15, 20])
    strategy = build_strategy(name, params)
    assert run_backtest(bars, strategy, D(1000)) == run_backtest(bars, strategy, D(1000), disclosures=(NOW,))
