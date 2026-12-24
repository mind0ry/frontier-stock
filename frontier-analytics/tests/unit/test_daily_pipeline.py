"""일일 파이프라인·일정·평가액 단위 테스트 (DB 대역): 실행 순서, 수집 실패 계좌 제외, 합성 데이터 구분, 다음 회차 계산, 벤치마크 곡선."""

import uuid
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from decimal import Decimal as D
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from frontier_analytics.api.schemas import JobSchedulePut
from frontier_analytics.errors import DomainError, UpstreamError
from frontier_analytics.evaluation.performance import max_drawdown
from frontier_analytics.jobs.schedules import next_run_at
from frontier_analytics.paper_trading.snapshots import benchmark_curve
from frontier_analytics.pipelines import daily
from frontier_analytics.pipelines.daily import with_benchmarks

NOW = datetime(2026, 12, 21, 22, 0, tzinfo=timezone.utc)  # 한국 시간 12월 22일 07:00


def _account(ids, **extra):
    return SimpleNamespace(**{"id": uuid.uuid4(), "strategy": "buy_and_hold", "instrument_ids": ids,
                              "data_source": None, "allow_synthetic": True, **extra})


@pytest.fixture
def pipeline(monkeypatch):
    state = SimpleNamespace(accounts=[], calls=[], status="succeeded", issues=[], strategy_error=None)

    def ingest(session, provider, ids, start, end, *_):
        state.calls.append(("ingest", ids, start.isoformat(), end.isoformat()))
        return SimpleNamespace(id="run", status=state.status, issues=state.issues, error="x")

    def run_strategy(session, account_id, *_):
        state.calls.append(("strategy", account_id))
        if state.strategy_error == account_id:
            raise DomainError("bad config")
        return {"orders": []}

    def snapshot(*_):
        state.calls.append(("snapshot",))
        return len(state.accounts)

    monkeypatch.setattr(daily, "list_accounts", lambda s: state.accounts)
    monkeypatch.setattr(daily, "ingest_daily_bars", ingest)
    monkeypatch.setattr(daily, "run_strategy", run_strategy)
    monkeypatch.setattr(daily, "take_snapshots", snapshot)
    provider = SimpleNamespace(info=SimpleNamespace(source="src", synthetic=True))
    state.run = lambda ids=(): daily.run_daily(
        SimpleNamespace(rollback=lambda: None), provider, list(ids), 10, True, None, (), NOW)
    return state


def test_order_dates_and_default_instruments(pipeline):
    pipeline.accounts = [_account(["B", "A"]), _account(["C"], data_source="other"), _account(["D"], allow_synthetic=False),
                         _account([], strategy=None)]
    pipeline.run()
    assert pipeline.calls == [("ingest", ["A", "B"], "2026-12-12", "2026-12-22"),
                              ("strategy", pipeline.accounts[0].id), ("snapshot",)]


def test_failed_instrument_skips_only_its_account(pipeline):
    pipeline.accounts = [_account(["A"]), _account(["B"]), _account(["C"])]
    pipeline.status, pipeline.issues = "partial", [{"instrument_id": "A", "code": "provider_error"},
                                                  {"instrument_id": "B", "code": "large_gap"}]
    pipeline.strategy_error = pipeline.accounts[1].id
    result = pipeline.run()["strategies"]
    assert "no fresh data: A" in result[0]["skipped"]
    assert result[1]["error"] == "bad config" and result[2]["orders"] == []


def test_ingestion_failure_is_retryable_and_stops_strategies(pipeline):
    pipeline.accounts, pipeline.status = [_account(["A"])], "failed"
    with pytest.raises(UpstreamError):
        pipeline.run()
    assert [c[0] for c in pipeline.calls] == ["ingest"]


def test_nothing_to_ingest(pipeline):
    with pytest.raises(DomainError):
        pipeline.run()


def test_market_benchmarks_added_by_currency():
    known = ["XKRX:069500", "ARCX:SPY"]
    assert with_benchmarks(["XKRX:005930"], known) == ["XKRX:005930", "XKRX:069500"]
    assert with_benchmarks(["XNAS:AAPL"], known) == ["ARCX:SPY", "XNAS:AAPL"]
    assert with_benchmarks(["XNAS:AAPL"], []) == ["XNAS:AAPL"]


def test_next_run_at_uses_local_time_and_weekdays():
    weekdays = [0, 1, 2, 3, 4]
    assert next_run_at(weekdays, "07:30", "Asia/Seoul", NOW) == datetime(2026, 12, 21, 22, 30, tzinfo=timezone.utc)
    friday = datetime(2026, 12, 25, 0, 0, tzinfo=timezone.utc)  # 금요일 09:00 KST → 다음은 월요일
    assert next_run_at(weekdays, "07:30", "Asia/Seoul", friday) == datetime(2026, 12, 27, 22, 30, tzinfo=timezone.utc)
    exactly = next_run_at([1], "07:00", "Asia/Seoul", NOW)  # 정각이면 다음 주
    assert exactly == NOW + timedelta(days=7)


def test_next_run_at_repeats_within_the_day():
    def after(hour, minute, day=24):
        at = datetime(2026, 12, day, hour, minute, tzinfo=ZoneInfo("Asia/Seoul"))
        return next_run_at([0, 1, 2, 3, 4], "08:00", "Asia/Seoul", at, "XKRX", 15, "18:30").astimezone(ZoneInfo("Asia/Seoul"))

    assert (after(7, 0).hour, after(7, 0).minute) == (8, 0)
    assert (after(8, 0).hour, after(8, 0).minute) == (8, 15)
    assert (after(10, 7).hour, after(10, 7).minute) == (10, 15)
    assert (after(18, 20).hour, after(18, 20).minute) == (18, 30)
    # 마지막 회차 뒤에는 다음 거래일 첫 회차 (12-25는 휴장, 26·27은 주말)
    assert (after(18, 30).day, after(18, 30).hour, after(18, 30).minute) == (28, 8, 0)


def test_schedule_validation():
    ok = {"kind": "daily_pipeline", "params": {}, "local_time": "07:30"}
    assert JobSchedulePut(**ok).enabled is False
    assert JobSchedulePut(**ok, repeat_minutes=15, until_time="18:30").repeat_minutes == 15
    for bad in ({"local_time": "24:00"}, {"timezone": "Asia/Nowhere"}, {"weekdays": [7]}, {"weekdays": []},
                {"kind": "replay"}, {"repeat_minutes": 15}, {"until_time": "18:00"}, {"repeat_minutes": 1, "until_time": "18:00"},
                {"repeat_minutes": 15, "until_time": "07:00"}):
        with pytest.raises(ValidationError):
            JobSchedulePut(**{**ok, **bad})


def test_benchmark_curve_uses_only_known_prices():
    t = [NOW + timedelta(days=i) for i in range(3)]
    closes = {"A": [(t[0], D(100)), (t[1] + timedelta(hours=1), D(200))], "B": [(t[0], D(10))]}
    assert benchmark_curve(t, closes, D(1000)) == [D(1000), D(1000), D(1500)]
    assert benchmark_curve(t, {"A": [(t[1], D(1))]}, D(1000)) is None
    assert benchmark_curve(t, {}, D(1000)) is None


def test_max_drawdown():
    assert max_drawdown([D(100), D(120), D(90), D(130)]) == -0.25
    assert max_drawdown([D(1), D(2)]) == 0
