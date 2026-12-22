"""일봉 품질 검사: 가격 관계(고가≥저가 등), 0 이하 가격, 음수 거래량, 중복 날짜, 시각 역전, 급변동 의심을 찾아 문제 목록으로 돌려준다.

error 등급은 저장하지 않고, warning 등급은 저장하되 수집 실행 기록에 남긴다.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Literal

from frontier_analytics.normalization.bars import DailyBar

# 전일 대비 이 비율 이상 변하면 경고 (상하한가·액면분할 미반영 등 확인용). 실측 후 보정한다.
JUMP_WARNING_RATIO = Decimal("0.35")


@dataclass(frozen=True)
class QualityIssue:
    instrument_id: str
    trade_date: str
    severity: Literal["error", "warning"]
    code: str
    message: str


def check_bar(bar: DailyBar) -> list[QualityIssue]:
    issues: list[QualityIssue] = []

    def add(severity: Literal["error", "warning"], code: str, message: str) -> None:
        issues.append(QualityIssue(bar.instrument_id, bar.trade_date.isoformat(), severity, code, message))

    if min(bar.open, bar.high, bar.low, bar.close) <= 0:
        add("error", "non_positive_price", "price must be positive")
    if bar.high < bar.low:
        add("error", "high_below_low", f"high {bar.high} < low {bar.low}")
    if not (bar.low <= bar.open <= bar.high and bar.low <= bar.close <= bar.high):
        add("error", "price_out_of_range", "open/close outside high-low range")
    if bar.volume < 0:
        add("error", "negative_volume", f"volume {bar.volume}")
    if bar.available_at.date() < bar.trade_date:
        add("error", "available_before_trade_date", "available_at precedes trade_date (future leak)")
    if bar.observed_at < bar.available_at:
        add("warning", "observed_before_available", "observed_at precedes available_at")
    if bar.volume == 0:
        add("warning", "zero_volume", "no trades (halt or holiday data?)")
    return issues


def check_series(bars: Sequence[DailyBar]) -> list[QualityIssue]:
    """같은 종목·출처의 일봉 묶음 검사 (개별 검사 + 중복 날짜 + 급변동)."""
    issues = [issue for bar in bars for issue in check_bar(bar)]
    seen: set[tuple[str, str]] = set()
    previous: dict[str, DailyBar] = {}
    for bar in sorted(bars, key=lambda b: (b.instrument_id, b.trade_date)):
        key = (bar.instrument_id, bar.trade_date.isoformat())
        if key in seen:
            issues.append(QualityIssue(*key, "error", "duplicate_date", "duplicate bar for the same date"))
            continue
        seen.add(key)
        prev = previous.get(bar.instrument_id)
        if prev is not None and prev.close > 0:
            change = abs(bar.close - prev.close) / prev.close
            if change >= JUMP_WARNING_RATIO:
                issues.append(
                    QualityIssue(*key, "warning", "large_jump", f"close changed {change:.1%} from previous bar")
                )
        previous[bar.instrument_id] = bar
    return issues


def has_error(issues: Sequence[QualityIssue], instrument_id: str, trade_date: str) -> bool:
    return any(i.severity == "error" and i.instrument_id == instrument_id and i.trade_date == trade_date for i in issues)
