"""전략 계좌 실행 단위 테스트 (DB 대역): 재실행 때 반대 방향 주문도 막는 멱등 키, 출처가 섞인 일봉 처리."""

import uuid
from datetime import date, datetime, timezone
from decimal import Decimal as D
from types import SimpleNamespace

from frontier_analytics.backtest.engine import CostModel
from frontier_analytics.errors import Conflict
from frontier_analytics.paper_trading import strategy_runner as runner


def _row(source="s", day=1):
    return SimpleNamespace(trade_date=date(2026, 1, day), open=D(100), high=D(100), low=D(100), close=D(100),
                           volume=1, source=source)


def test_rerun_with_opposite_direction_reuses_key_and_is_skipped(monkeypatch):
    account = SimpleNamespace(id=uuid.uuid4(), strategy="buy_and_hold", strategy_params={}, reserved_cash=D(0), instrument_ids=["A"],
                              data_source=None, allow_synthetic=True, replay_clock=None)
    held = SimpleNamespace(quantity=0, exchange="TEST", asset_type="stock")
    session = SimpleNamespace(get=lambda model, key: account if model is runner.PaperAccount else held)
    equity, used = [D(1010)], {}

    def place_order(session, req, costs, synthetic, idempotency_key, now, *, commit):
        assert commit is True
        request = (req.side, req.quantity)
        if used.setdefault(idempotency_key, request) != request:
            raise Conflict("different request")
        return SimpleNamespace(id=uuid.uuid4(), instrument_id="A", side=req.side, quantity=req.quantity, filled_quantity=req.quantity,
                               status="filled", reject_reason=None), True

    monkeypatch.setattr(runner, "valuation", lambda *a: {"equity": equity[0]})
    monkeypatch.setattr(runner, "_recent_bars", lambda *a: [_row()])
    monkeypatch.setattr(runner, "place_order", place_order)
    monkeypatch.setattr(runner, "pending_orders", lambda *a: [])
    monkeypatch.setattr(runner, "apply_corporate_actions", lambda *a, commit: 0)
    monkeypatch.setattr(runner, "adjusted_bars", lambda session, rows: rows)
    costs = CostModel(D(0), D(0), D(0))
    first = runner.run_strategy(session, account.id, costs, ())
    assert first["orders"][0]["side"] == "buy" and first["orders"][0]["quantity"] == 10
    # 비용으로 평가액이 줄어 목표가 9주가 되어도 같은 기준일에는 매도하지 않는다
    held.quantity, equity[0] = 10, D(990)
    again = runner.run_strategy(session, account.id, costs, ())
    assert again["orders"] == [{"instrument_id": "A", "side": "sell", "skipped": "already ordered for this trade date"}]


def test_recent_bars_use_single_latest_source():
    rows = [_row("new", 3), _row("old", 2), _row("new", 1)]  # 최신순 질의 결과
    session = SimpleNamespace(scalars=lambda query: rows)
    account = SimpleNamespace(data_source=None, allow_synthetic=True)
    bars = runner._recent_bars(session, account, "A", datetime.now(timezone.utc), ())
    assert [(b.source, b.trade_date.day) for b in bars] == [("new", 1), ("new", 3)]
