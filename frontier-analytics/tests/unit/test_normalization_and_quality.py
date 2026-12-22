"""정규화·품질 검사 단위 테스트: Decimal 변환, naive 시각 거부, 가격 관계 오류, 미래 정보 누출, 중복·급변동 감지."""

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import pytest

from frontier_analytics.data_quality.bars import check_bar, check_series, has_error
from frontier_analytics.normalization.bars import NormalizationError, normalize_daily_bar

T = datetime(2026, 12, 1, 7, 0, tzinfo=timezone.utc)


def _bar(**overrides):
    values = dict(
        instrument_id="XKRX:005930",
        trade_date=date(2026, 12, 1),
        open="100",
        high="110",
        low="95",
        close="105",
        volume=1000,
        currency="KRW",
        adjusted=False,
        source="test",
        available_at=T,
        observed_at=T + timedelta(minutes=5),
    )
    values.update(overrides)
    return normalize_daily_bar(**values)


def test_float_converted_via_string():
    assert _bar(close=105.1).close == Decimal("105.1")


def test_naive_datetime_rejected():
    with pytest.raises(NormalizationError):
        _bar(available_at=datetime(2026, 12, 1, 7, 0))


def test_invalid_number_rejected():
    with pytest.raises(NormalizationError):
        _bar(open="abc")
    with pytest.raises(NormalizationError):
        _bar(open="NaN")


def test_clean_bar_has_no_issues():
    assert check_bar(_bar()) == []


@pytest.mark.parametrize(
    ("overrides", "code"),
    [
        ({"high": "90"}, "high_below_low"),
        ({"low": "0"}, "non_positive_price"),
        ({"close": "120"}, "price_out_of_range"),
        ({"volume": -1}, "negative_volume"),
        ({"available_at": T - timedelta(days=2)}, "available_before_trade_date"),
    ],
)
def test_errors_detected(overrides, code):
    codes = {i.code for i in check_bar(_bar(**overrides)) if i.severity == "error"}
    assert code in codes


def test_series_duplicate_and_jump():
    day2 = date(2026, 12, 2)
    bars = [
        _bar(),
        _bar(),
        _bar(trade_date=day2, open="150", high="160", low="145", close="155", available_at=T + timedelta(days=1)),
    ]
    issues = check_series(bars)
    assert any(i.code == "duplicate_date" for i in issues)
    assert any(i.code == "large_jump" and i.severity == "warning" for i in issues)
    assert has_error(issues, "XKRX:005930", "2026-12-01")
    assert not has_error(issues, "XKRX:005930", "2026-12-02")
