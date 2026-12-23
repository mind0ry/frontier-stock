"""현금배당 통합 테스트: API 시점 조회, 백테스트 현금 유입, 모의 계좌 지급 자격과 중복 방지."""

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from frontier_analytics.backtest.engine import CostModel
from frontier_analytics.db import _session_factory
from frontier_analytics.normalization.bars import normalize_daily_bar
from frontier_analytics.paper_trading import service as paper
from frontier_analytics.paper_trading.snapshots import take_snapshots
from frontier_analytics.storage.market_data import upsert_bars

STOCK = "XKRX:005930"
OTHER = "XKRX:000660"
SOURCE = "test-raw"
FIRST = date(2026, 12, 7)
FREE = CostModel(Decimal(0), Decimal(0), Decimal(0))


def _when(offset):
    day = FIRST + timedelta(days=offset)
    return datetime(day.year, day.month, day.day, 10, tzinfo=timezone.utc)


def test_dividend_flow(client):
    client.post("/api/v1/ingestion/instruments", json={"provider": "fixture"})
    path = f"/api/v1/instruments/{STOCK}/dividends"
    body = {"pay_date": "2026-12-11", "amount_per_share": "1", "source": "test-announcement",
            "source_ref": "notice-0001", "available_at": "2026-12-08T05:00:00Z"}
    record = f"{path}/2026-12-09"
    put = client.put(record, json=body)
    assert put.status_code == 200 and put.json()["currency"] == "KRW"
    assert client.put(record, json=body).json() == put.json()
    assert client.put(record, json={**body, "amount_per_share": "2"}).status_code == 409
    assert client.put(record, json={**body, "pay_date": "2026-12-07"}).status_code == 400
    assert client.put(record, json={**body, "synthetic": True, "amount_per_share": "999"}).status_code == 200
    assert client.get(path, params={"as_of": "2026-12-08T04:59:59Z"}).json() == []
    assert len(client.get(path).json()) == 1 and len(client.get(path, params={"include_synthetic": True}).json()) == 2

    with _session_factory()() as session:
        for instrument in (STOCK, OTHER):
            for offset in range(5):
                now = _when(offset)
                price = 9 if instrument == STOCK and offset >= 2 else 10
                upsert_bars(session, [normalize_daily_bar(
                    instrument_id=instrument, trade_date=now.date(), open=price, high=price, low=price, close=price,
                    volume=10_000, currency="KRW", adjusted=False, source=SOURCE, available_at=now, observed_at=now,
                )])
        seller = paper.create_account(session, "seller", "KRW", Decimal(1000), False, None)
        buyer = paper.create_account(session, "buyer", "KRW", Decimal(1000), False, None)
        for account, side, day in [(seller, "buy", 1), (seller, "sell", 2), (buyer, "buy", 2)]:
            order, _ = paper.place_order(session, paper.OrderRequest(account.id, STOCK, side, 100), FREE, (), now=_when(day))
            assert order.status == "filled"
        take_snapshots(session, (), _when(3))
        assert seller.cash == 900 and buyer.cash == 100
        take_snapshots(session, (), _when(4))
        take_snapshots(session, (), _when(4))
        assert seller.cash == 1000 and buyer.cash == 100
        assert paper.performance(session, seller.id)["cash_dividends"] == "100"
        assert "cash_dividends" not in paper.performance(session, buyer.id)

    params = {"strategy": "buy_and_hold", "start": FIRST.isoformat(), "end": _when(4).date().isoformat(),
              "data_source": SOURCE, "initial_cash": "1000",
              "costs": {"commission_bps": "0", "slippage_bps": "0", "sell_tax_bps": "0"}}
    result = client.post("/api/v1/backtests", json={**params, "instrument_id": STOCK}).json()
    assert result["metrics"]["total_return"] == 0 and result["equity"][-2][1] == "900.00"
    assert result["metrics"]["cash_dividends"] == result["benchmark_metrics"]["cash_dividends"] == "100"
    portfolio = client.post("/api/v1/backtests/portfolio", json={**params, "instrument_ids": [STOCK, OTHER]}).json()
    assert portfolio["metrics"]["cash_dividends"] == portfolio["benchmark_metrics"]["cash_dividends"] == "50"
