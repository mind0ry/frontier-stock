"""시장 상태·스크리닝·모의 계좌 부분 체결 통합 테스트 (실제 PostgreSQL 필요): 시점 제한, 합성 데이터 제외, 유동성·품질 제외와 건수, 분할 반영, 정렬."""

from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal

SOURCE = "test-market"
END = date(2026, 12, 18)


def _add(session, instrument_id, closes, volume=1_000_000, asset_type="stock", active=True, source=SOURCE, end=END):
    from frontier_analytics.instruments.models import Instrument
    from frontier_analytics.normalization.bars import normalize_daily_bar
    from frontier_analytics.storage.market_data import upsert_bars

    exchange, symbol = instrument_id.split(":")
    session.add(Instrument(instrument_id=instrument_id, exchange=exchange, symbol=symbol, name=symbol, currency="KRW",
                           asset_type=asset_type, is_active=active, source=source))
    session.flush()
    bars = []
    for offset, close in enumerate(reversed(closes)):
        day = end - timedelta(days=offset)
        ready = datetime.combine(day, time(9), timezone.utc)
        amount = volume[-1 - offset] if isinstance(volume, list) else volume
        bars.append(normalize_daily_bar(instrument_id=instrument_id, trade_date=day, open=close, high=close, low=close, close=close,
                                        volume=amount, currency="KRW", adjusted=False, source=source, available_at=ready,
                                        observed_at=ready))
    upsert_bars(session, bars)


def test_market_regime(client):
    from frontier_analytics.db import session_factory

    with session_factory()() as s:
        _add(s, "XKRX:069500", [1000 + i for i in range(100)] + [900], asset_type="etf")
        s.commit()
    url = "/api/v1/market-regime"
    krw, usd = client.get(url, params={"as_of": "2026-12-18T10:00:00Z"}).json()
    assert (krw["currency"], krw["trend"], krw["last_trade_date"], krw["bars_used"]) == ("KRW", "sideways", "2026-12-18", 101)
    assert krw["since"] == "2026-12-18" and krw["high_volatility"] is None
    assert usd["state"] is None and usd["bars_used"] == 0
    # 마지막 날의 하락을 아직 모르던 시점
    before = client.get(url, params={"as_of": "2026-12-18T08:00:00Z"}).json()[0]
    assert before["state"] == "bull" and before["last_trade_date"] == "2026-12-17" and before["since"] < "2026-12-17"
    assert client.get(url, params={"as_of": "2026-12-18T08:00:00"}).status_code == 422


def test_screener(client):
    from frontier_analytics.db import session_factory
    from frontier_analytics.providers.registry import SYNTHETIC_SOURCES
    from frontier_analytics.storage.adjustments import Adjustment, store

    rising = [10_000 + 100 * i for i in range(61)]
    with session_factory()() as s:
        _add(s, "XKRX:000001", rising, volume=[1_000_000] * 60 + [3_000_000])
        _add(s, "XKRX:000002", [20_000] * 30)
        _add(s, "XKRX:000003", rising, volume=100)  # 거래대금 부족
        _add(s, "XKRX:000004", [10_000] * 40, volume=[1_000_000] * 35 + [0] + [1_000_000] * 4)  # 거래 없는 날
        _add(s, "XKRX:000005", [50_000] * 30 + [1_000] * 31)  # 50:1 분할 (조정 기록 있음)
        store(s, "XKRX:000005", SOURCE, [Adjustment(END - timedelta(days=30), Decimal("0.02"))])
        _add(s, "XKRX:000006", [50_000] * 50 + [1_000] * 11)  # 조정 기록 없는 급변
        _add(s, "XKRX:000007", [10_000] * 40, end=END - timedelta(days=20))  # 오래된 시세
        _add(s, "XKRX:000008", [10_000] * 10)  # 이력 부족
        _add(s, "XKRX:000009", rising, active=False)  # 지금은 상장폐지
        _add(s, "XKRX:000010", rising, source=SYNTHETIC_SOURCES[0])
        _add(s, "XKRX:069500", rising, asset_type="etf")
        s.commit()

    def screen(**params):
        response = client.get("/api/v1/screener", params={"currency": "KRW", "as_of": "2026-12-18T10:00:00Z", **params})
        assert response.status_code == 200, response.text
        return response.json()

    def ids(body):
        return [i["instrument_id"][-1] for i in body["items"]]

    body = screen(min_avg_value="500000000")
    assert ids(body) == ["1", "9", "2", "5"]  # 20일 수익률 순, 같으면 종목 코드 순
    assert (body["evaluated"], body["matched"]) == (9, 4)
    assert body["excluded"] == {"illiquid": 1, "quality": 2, "stale": 1, "short_history": 1}
    first, split = body["items"][0], body["items"][3]
    assert first["volume_ratio"] == "3" and first["return_20d"] == "0.142857" and Decimal(first["return_60d"]) == Decimal("0.6")
    assert split["return_60d"] == "0" and split["quality_flags"] == []
    assert ids(screen(min_avg_value="500000000", sort="return_60d", order="asc")) == ["5", "1", "9", "2"]  # 값이 없으면 맨 뒤
    assert ids(screen(min_avg_value="500000000", min_volume_ratio="2")) == ["1"]
    assert ids(screen(min_avg_value="500000000", above_sma_60="true", limit=1)) == ["1"]
    assert {"4", "6"} <= set(ids(screen(min_avg_value="0", include_flagged="true")))
    assert "0" in ids(screen(include_synthetic="true"))
    assert screen()["min_avg_value"] == "1000000000"
    # 하루 전에는 마지막 날의 거래량 급증을 알 수 없다
    earlier = screen(min_avg_value="500000000", as_of="2026-12-17T10:00:00Z")["items"][0]
    assert earlier["last_trade_date"] == "2026-12-17" and earlier["volume_ratio"] == "1"


def test_paper_order_partial_fill(client):
    """모의 계좌는 그날 거래량의 10%까지만 체결하고, 같은 일봉의 주문끼리 한도를 함께 쓴다."""
    from frontier_analytics.db import session_factory
    from frontier_analytics.paper_trading import service as paper

    now = datetime(2026, 12, 18, 10, tzinfo=timezone.utc)
    stock = "XKRX:000001"
    with session_factory()() as s:
        _add(s, stock, [1000, 1000], volume=[1000, 505])
        s.commit()
        account = paper.create_account(s, "thin", "KRW", Decimal(1_000_000), False, None)

        def order(side, quantity, key=None):
            result, _ = paper.place_order(s, paper.OrderRequest(account.id, stock, side, quantity), paper.PAPER_COSTS, (), key, now)
            return result

        first = order("buy", 30, "k")
        assert (first.status, first.filled_quantity) == ("filled", 30) and order("buy", 30, "k").id == first.id
        second = order("buy", 100)
        assert (second.status, second.quantity, second.filled_quantity) == ("partially_filled", 100, 20)
        third = order("sell", 10)
        assert third.status == "rejected" and "no liquidity: volume 505" in third.reject_reason and third.filled_quantity == 0
        assert paper.positions(s, account.id)[0].quantity == 50
        assert account.cash == Decimal(1_000_000) - first.fill_price * 50 - first.fee - second.fee
        assert second.fee == second.fill_price * 20 * Decimal("0.00015")
        account_id = account.id
    listed = client.get(f"/api/v1/paper/accounts/{account_id}/orders").json()
    assert sorted((o["status"], o["filled_quantity"]) for o in listed) == [("filled", 30), ("partially_filled", 20), ("rejected", 0)]


def test_mentions_use_active_instruments(client):
    base = {"exchange": "XKRX", "currency": "KRW", "asset_type": "stock", "source": "t", "external_ids": {}}
    for code, name, active in (("005930", "삼성전자", True), ("111111", "사라진회사", False)):
        client.put(f"/api/v1/instruments/XKRX:{code}", json={**base, "instrument_id": f"XKRX:{code}", "symbol": code, "name": name, "is_active": active})
    found = client.post("/api/v1/instruments/mentions", json={"text": "삼성전자와 사라진회사, 애플"}).json()
    assert [i["instrument_id"] for i in found] == ["XKRX:005930"]
