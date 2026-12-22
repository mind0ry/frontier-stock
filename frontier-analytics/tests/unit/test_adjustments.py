"""가격 조정 단위 테스트: 비율 추출(반올림 오차·분할·연속 조정), 시점별 적용, 보유 수량 조정, 거래 성과 계산."""

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace

import httpx

from frontier_analytics.evaluation.performance import Fill, closed_trades
from frontier_analytics.events.detector import BarPoint, detect
from frontier_analytics.paper_trading.corporate_actions import split_quantity
from frontier_analytics.providers.http import RateLimiter
from frontier_analytics.providers.kis import KisProvider, TokenCache
from frontier_analytics.storage.adjustments import Adjustment, apply, derive

D = Decimal
T0 = date(2026, 1, 5)


def _days(values):
    return [(T0 + timedelta(days=i), D(v)) for i, v in enumerate(values)]


def _rows(values, volume=100):
    return [SimpleNamespace(instrument_id="X", trade_date=d, open=v, high=v, low=v, close=v, volume=volume, source="kis",
                            available_at=datetime(d.year, d.month, d.day, 9, tzinfo=timezone.utc)) for d, v in _days(values)]


def test_derive_split_exact_ratio():
    raw = _days([2650000, 2600000, 52100, 53000])
    adjusted = dict(_days([53000, 52000, 52100, 53000]))
    (item,) = derive(raw, adjusted)
    assert item.ex_date == T0 + timedelta(days=2) and item.ratio == D("0.02")


def test_derive_ignores_rounding_noise():
    raw = _days([12345, 12355, 12340, 12399, 12001])
    adjusted = {d: (v * D("0.2")).quantize(D(1)) for d, v in raw}
    assert derive(raw, adjusted) == []
    assert derive(raw, dict(raw)) == [] and derive(raw, {}) == []


def test_derive_uses_cent_rounding_for_usd():
    raw, adjusted = _days([400, 404, 101]), dict(_days([100, 101, 101]))
    assert [a.ratio for a in derive(raw, adjusted, "USD")] == [D("0.25")]
    small = _days(["8.00", "8.00", "2.00"])  # 1원 오차를 쓰면 놓치는 저가주
    assert [a.ratio for a in derive(small, dict(_days([2, 2, 2])), "USD")] == [D("0.25")]


def test_derive_two_events_and_reverse_split():
    raw = _days([1000, 1010, 10100, 10200, 5100])  # 10:1 병합, 이후 2:1 분할
    adjusted = dict(_days([5000, 5050, 5050, 5100, 5100]))
    assert [a.ratio for a in derive(raw, adjusted)] == [D(10), D("0.5")]


def test_apply_uses_only_events_up_to_last_bar():
    split = Adjustment(T0 + timedelta(days=2), D("0.02"))
    bars = apply(_rows([5000, 5100, 102]), [split])
    assert [b.close for b in bars] == [100, 102, 102] and [b.volume for b in bars] == [5000, 5000, 100]
    before = apply(_rows([5000, 5100]), [split])
    assert [b.close for b in before] == [5000, 5100]


def test_split_is_not_a_price_jump():
    split = Adjustment(T0 + timedelta(days=2), D("0.02"))

    def events(bars):
        return detect([BarPoint("X", b.trade_date, b.close, b.volume, b.available_at, "kis") for b in bars])

    rows = _rows([5000, 5100, 102])
    assert events(rows) and not events(apply(rows, [split]))


def test_split_quantity_keeps_value():
    assert split_quantity(3, D("0.02")) == (150, 0)
    assert split_quantity(1000, D("0.1428571429"))[0] == 7000
    whole, fraction = split_quantity(25, D(10))
    assert whole == 2 and fraction == D("0.5")


def test_closed_trades_across_split():
    fills = [Fill("X", "buy", 1, D(5000)), Fill("X", "split", 49, D(0)), Fill("X", "sell", 50, D(110))]
    assert closed_trades(fills)[0]["pnl"] == 500


def test_kis_requests_adjusted_prices():
    seen = []

    def handler(request):
        if request.url.path == "/oauth2/tokenP":
            return httpx.Response(200, json={"access_token": "t", "access_token_token_expired": "2099-01-01 00:00:00"})
        seen.append(request.url.params["FID_ORG_ADJ_PRC"])
        return httpx.Response(200, json={"rt_cd": "0", "output2": [{"stck_bsop_date": "20260105", "stck_clpr": "53000"}]})

    provider = KisProvider("k", "s", "paper", httpx.MockTransport(handler), TokenCache(), RateLimiter(0))
    assert provider.fetch_adjusted_closes("XKRX:005930", T0, T0) == {T0: D(53000)} and seen == ["0"]
