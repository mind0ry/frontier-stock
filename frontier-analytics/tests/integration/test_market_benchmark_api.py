"""모의 계좌 시장 비교 통합 테스트: 거래소 거래일·출처·이용 가능 시각을 맞춘 ETF 수익률과 API 호환성을 확인한다."""

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import pytest

from frontier_analytics.backtest.engine import CostModel
from frontier_analytics.db import _session_factory
from frontier_analytics.instruments.models import Instrument
from frontier_analytics.normalization.bars import normalize_daily_bar
from frontier_analytics.paper_trading import service as paper
from frontier_analytics.paper_trading.snapshots import PaperEquitySnapshot, take_snapshots
from frontier_analytics.storage.adjustments import Adjustment, store
from frontier_analytics.storage.market_data import upsert_bars

FREE = CostModel(Decimal(0), Decimal(0), Decimal(0))


@pytest.mark.parametrize(("currency", "stock", "etf", "taken_at"), [
    ("KRW", "XKRX:005930", "XKRX:069500", datetime(2026, 12, 14, 10, tzinfo=timezone.utc)),
    ("USD", "XNAS:AAPL", "ARCX:SPY", datetime(2026, 12, 15, 1, tzinfo=timezone.utc)),
])
def test_market_benchmark_history(client, currency, stock, etf, taken_at):
    first_trade_day = date(2026, 12, 14)
    one_day = timedelta(days=1)
    one_hour = timedelta(hours=1)

    def bar(instrument_id, offset, close, source="test-market", delay=timedelta(0)):
        ready = taken_at + offset * one_day + delay
        return normalize_daily_bar(
            instrument_id=instrument_id, trade_date=first_trade_day + offset * one_day,
            open=close, high=close, low=close, close=close, volume=100,
            currency=currency, adjusted=False, source=source, available_at=ready, observed_at=ready,
        )

    with _session_factory()() as s:
        for instrument_id, kind in [(stock, "stock"), (etf, "etf")]:
            exchange, symbol = instrument_id.split(":")
            s.add(Instrument(instrument_id=instrument_id, exchange=exchange, symbol=symbol, name=symbol,
                             currency=currency, asset_type=kind, source="test-market"))
        s.flush()
        upsert_bars(s, [bar(stock, -1, 100), bar(stock, 0, 100), bar(stock, 1, 120), bar(stock, 2, 130), bar(stock, 3, 140),
                        bar(etf, 0, 100), bar(etf, 1, 105, source="other"), bar(etf, 2, 107, delay=one_hour), bar(etf, 3, 55)])
        store(s, etf, "test-market", [Adjustment(first_trade_day + 3 * one_day, Decimal("0.5"))])
        account = paper.create_account(s, "hold", currency, Decimal(1000), False, None,
                                       "buy_and_hold", instrument_ids=[stock], data_source="test-market")
        cash_account = paper.create_account(s, "cash", currency, Decimal(1000), False, None,
                                            "buy_and_hold", instrument_ids=[stock], data_source="test-market")
        order, _ = paper.place_order(s, paper.OrderRequest(account.id, stock, "buy", 1), FREE, (), now=taken_at)
        assert order.status == "filled"
        s.add(PaperEquitySnapshot(account_id=account.id, snapshot_date=taken_at.date() - one_day,
                                  taken_at=taken_at - one_day, equity=1000, cash=1000, market_value=0))
        s.commit()
        for offset in range(4):
            assert take_snapshots(s, (), taken_at + offset * one_day) == 2
        # 같은 날짜에 더 오래된 작업이 끝나도 새 스냅샷의 ETF 비교값이 유지된다.
        take_snapshots(s, (), taken_at + 3 * one_day - one_hour)
        account_id, cash_account_id = account.id, cash_account.id

    response = client.get(f"/api/v1/paper/accounts/{account_id}/equity")
    assert response.status_code == 200
    history = response.json()
    assert history["market_benchmark_id"] == etf
    legacy, base, wrong_source, late_etf, split = history["points"]
    assert all(point["market_return"] is None for point in (legacy, wrong_source, late_etf))
    assert Decimal(late_etf["equity"]) == 1030
    assert base["market_trade_date"] == first_trade_day.isoformat()
    assert base["date"] == taken_at.date().isoformat()
    assert Decimal(base["market_return"]) == 0
    assert split["market_source"] == "test-market"
    assert Decimal(split["market_return"]) == Decimal("0.10")
    assert Decimal(split["market_excess_return"]) == Decimal("-0.06")
    assert Decimal(split["benchmark_equity"]) == 1400
    assert history["metrics"]["excess_return"] == -0.36

    cash = client.get(f"/api/v1/paper/accounts/{cash_account_id}/equity").json()["points"][-1]
    assert Decimal(cash["market_excess_return"]) == Decimal("-0.10")
