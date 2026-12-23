"""가격 조정 통합 테스트 (실제 PostgreSQL 필요): 분할이 있는 공급자 대역으로 수집 → 조정 저장, 이벤트 없음, 백테스트, 모의 계좌 수량 조정."""

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from frontier_analytics.backtest.engine import CostModel
from frontier_analytics.collectors.batch import ingest_daily_bars
from frontier_analytics.db import _session_factory
from frontier_analytics.events.detector import Thresholds
from frontier_analytics.normalization.bars import normalize_daily_bar
from frontier_analytics.paper_trading import service as paper
from frontier_analytics.providers.kis import INFO

ID = "XKRX:005930"
FREE = CostModel(Decimal(0), Decimal(0), Decimal(0))


class SplitProvider:
    """마지막 날 50:1로 분할된 종목."""

    info = INFO

    def __init__(self, last: date):
        self.days = [last - timedelta(days=i) for i in range(9, -1, -1)]

    def fetch_daily_bars(self, instrument_id, start, end):
        result = []
        for day in self.days:
            if not start <= day <= end:
                continue
            price = 1000 if day == self.days[-1] else 50000
            ready = datetime(day.year, day.month, day.day, tzinfo=timezone.utc)
            result.append(normalize_daily_bar(
                instrument_id=instrument_id, trade_date=day, open=price, high=price, low=price, close=price, volume=10_000,
                currency="KRW", adjusted=False, source="kis", available_at=ready, observed_at=ready))
        return result

    def fetch_adjusted_closes(self, instrument_id, start, end):
        return {d: Decimal(1000) for d in self.days if start <= d <= end}


def test_split_flow(client):
    client.post("/api/v1/ingestion/instruments", json={"provider": "fixture"})
    today = datetime.now(timezone.utc).date()
    provider = SplitProvider(today)
    before = today - timedelta(days=1)
    with _session_factory()() as s:
        ingest_daily_bars(s, provider, [ID], provider.days[0], before, Thresholds())
        account = paper.create_account(s, "split", "KRW", Decimal(100000), False, None)
        order, _ = paper.place_order(s, paper.OrderRequest(account.id, ID, "buy", 2), FREE, ())
        assert order.status == "filled" and account.cash == 0
        # 분할 당일만 따로 수집해도 저장된 앞 일봉과 비교해 조정을 찾는다
        run = ingest_daily_bars(s, provider, [ID], today, today, Thresholds())
        assert run.status == "succeeded" and run.events_detected == 0
        assert paper.apply_corporate_actions(s, account, (), datetime.now(timezone.utc)) == 1
        assert paper.apply_corporate_actions(s, account, (), datetime.now(timezone.utc)) == 0
        value = paper.valuation(s, account, ())
        assert value["positions"][0]["quantity"] == 100 and value["equity"] == 100000
        sold, _ = paper.place_order(s, paper.OrderRequest(account.id, ID, "sell", 100), FREE, ())
        assert sold.status == "filled" and Decimal(paper.performance(s, account.id)["realized_pnl"]) == 0

    context = client.get(f"/api/v1/instruments/{ID}/context").json()
    assert context["price_adjustments"] == [{"ex_date": today.isoformat(), "ratio": "0.02"}]
    assert Decimal(context["indicators"]["return_1d"]) == 0
    run = client.post("/api/v1/backtests", json={
        "instrument_id": ID, "strategy": "buy_and_hold", "start": provider.days[0].isoformat(), "end": today.isoformat(),
        "data_source": "kis", "costs": {"commission_bps": "0", "slippage_bps": "0", "sell_tax_bps": "0"}}).json()
    assert run["metrics"]["total_return"] == 0 and run["metrics"]["price_adjustments"] == 1
    assert 'queue_items{queue="jobs"' in client.get("/metrics").text


def test_missing_sessions_are_reported_as_warning(client):
    """실제 공급자가 거래일을 빠뜨리면 수집은 성공으로 두고 경고만 남긴다. 휴장일(12-25, 12-31)은 빠진 것으로 보지 않는다."""
    client.post("/api/v1/ingestion/instruments", json={"provider": "fixture"})
    provider = SplitProvider(date(2025, 12, 26))
    provider.days.remove(date(2025, 12, 23))
    provider.fetch_adjusted_closes = lambda *_: {}
    with _session_factory()() as s:
        run = ingest_daily_bars(s, provider, [ID], date(2025, 12, 22), date(2025, 12, 31))
        issues = [i for i in run.issues if i["code"] == "missing_sessions"]
        assert run.status == "succeeded" and len(issues) == 1
        assert (issues[0]["severity"], issues[0]["trade_date"]) == ("warning", "2025-12-23")
        assert issues[0]["message"] == "3 sessions without bars: 2025-12-23, 2025-12-29, 2025-12-30"
