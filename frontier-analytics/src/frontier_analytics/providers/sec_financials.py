"""SEC companyfacts 해석: 회사 전체 XBRL 값에서 10-Q·10-K 보고서별 주요 계정을 골라 FinancialReport로 바꾼다.

규격: https://www.sec.gov/search-filings/edgar-application-programming-interfaces . 값마다 어느 보고서(accn)에 실렸는지가 있으므로
보고서별로 묶어 제출일 이후에만 알 수 있었던 값으로 다룬다. 응답의 fy·fp는 보고서 기준이라 기간 판단에 쓰지 않고 start·end를 쓴다.
"""

from collections import defaultdict
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

from frontier_analytics.fundamentals.models import FinancialReport
from frontier_analytics.providers.base import ProviderError

US_TZ = ZoneInfo("America/New_York")
FORMS = ("10-Q", "10-K", "10-Q/A", "10-K/A")
SHARES_CONCEPT = "CommonStockSharesOutstanding"
# 회사마다 쓰는 이름이 달라 앞에 있는 것부터 찾는다
INCOME_CONCEPTS = {
    "revenue": ("Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax",
                "RevenueFromContractWithCustomerIncludingAssessedTax", "SalesRevenueNet"),
    "operating_income": ("OperatingIncomeLoss",),
    "net_income": ("NetIncomeLoss", "ProfitLoss"),
}
BALANCE_CONCEPTS = {
    "assets": ("Assets",),
    "liabilities": ("Liabilities",),
    "equity": ("StockholdersEquity", "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest"),
}
# 52·53주 회계연도 때문에 기간과 전년 같은 날짜가 며칠씩 어긋난다
_SLACK_DAYS = 10

Facts = dict[str, dict[tuple[date | None, date], Decimal]]


def _by_report(data: dict[str, Any]) -> tuple[dict[str, Facts], dict[str, date]]:
    gaap = data["facts"].get("us-gaap", {})
    reports: dict[str, Facts] = defaultdict(lambda: defaultdict(dict))
    filed: dict[str, date] = {}
    for concepts in (*INCOME_CONCEPTS.values(), *BALANCE_CONCEPTS.values(), (SHARES_CONCEPT,)):
        for concept in concepts:
            unit = "shares" if concept == SHARES_CONCEPT else "USD"
            for fact in gaap.get(concept, {}).get("units", {}).get(unit, []):
                if fact["form"] not in FORMS:
                    continue
                start = date.fromisoformat(fact["start"]) if fact.get("start") else None
                reports[fact["accn"]][concept][(start, date.fromisoformat(fact["end"]))] = Decimal(str(fact["val"]))
                filed[fact["accn"]] = date.fromisoformat(fact["filed"])
    return reports, filed


def _longest(values: dict[tuple[date | None, date], Decimal], end: date) -> tuple[int, Decimal] | None:
    """end에 끝나는 기간 중 가장 긴 것 (회계연도 시작부터의 누적)."""
    found = [((end - s).days + 1, v) for (s, e), v in values.items() if s is not None and e == end]
    return max(found, key=lambda x: x[0]) if found else None


def _prior(values: dict[tuple[date | None, date], Decimal], end: date, days: int) -> Decimal | None:
    for (s, e), value in values.items():
        if s is not None and abs((end - e).days - 365) <= _SLACK_DAYS and abs((e - s).days + 1 - days) <= _SLACK_DAYS:
            return value
    return None


def _report(
    instrument_id: str, number: str, facts: Facts, filed: date, now: datetime, single_class: bool,
) -> FinancialReport | None:
    ends = [e for c in INCOME_CONCEPTS["net_income"] for (_, e) in facts.get(c, {})]
    if not ends:
        return None
    end = max(ends)
    values: dict[str, Decimal] = {}
    prior: dict[str, Decimal] = {}
    longest = 0
    # 순이익 기간을 이 보고서의 누적 기간으로 삼고, 기간이 다른 항목(3개월만 적은 값 등)은 섞지 않는다
    for name in ("net_income", "revenue", "operating_income"):
        for concept in INCOME_CONCEPTS[name]:
            found = _longest(facts.get(concept, {}), end)
            if found is None or (longest and abs(found[0] - longest) > _SLACK_DAYS):
                continue
            longest = longest or found[0]
            values[name] = found[1]
            if (before := _prior(facts[concept], end, found[0])) is not None:
                prior[name] = before
            break
    for name, concepts in BALANCE_CONCEPTS.items():
        for concept in concepts:
            if (None, end) in facts.get(concept, {}):
                values[name] = facts[concept][(None, end)]
                break
    months = round(longest / 30.4)
    # 일부 항목만 고친 정정 보고서가 원래 보고서를 가리지 않도록 순이익과 자산이 모두 있는 것만 쓴다
    if "net_income" not in values or "assets" not in values or months not in (3, 6, 9, 12):
        return None
    received = datetime(filed.year, filed.month, filed.day, tzinfo=US_TZ)
    shares = facts.get(SHARES_CONCEPT, {}).get((None, end)) if single_class else None
    valid_shares = (shares is not None and shares.is_finite() and 0 < shares < 2**63
                    and shares == shares.to_integral_value())
    return FinancialReport(
        instrument_id=instrument_id, source="sec_edgar", report_id=number, period_end=end, months=months,
        basis="consolidated", currency="USD", values=values, prior=prior,
        available_at=max(received, min(now, received + timedelta(days=1))), observed_at=now,
        shares_outstanding=int(shares) if valid_shares else None, shares_cover_company=valid_shares)


def parse_company_facts(
    data: dict[str, Any], instrument_id: str, since: date, now: datetime, single_class: bool = True,
) -> list[FinancialReport]:
    try:
        reports, filed = _by_report(data)
        found = [_report(instrument_id, number, facts, filed[number], now, single_class) for number, facts in reports.items()]
    except (KeyError, TypeError, ValueError, AttributeError, ArithmeticError) as exc:
        raise ProviderError(f"sec_edgar: unexpected company facts ({type(exc).__name__})") from None
    return sorted((r for r in found if r is not None and r.period_end >= since), key=lambda r: (r.period_end, r.available_at))
