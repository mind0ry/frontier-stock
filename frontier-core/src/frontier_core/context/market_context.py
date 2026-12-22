"""업무용 시장 자료 조회: 업무 제목·지시에 적힌 종목 ID의 시세 요약과 재무를 analytics에서 가져와 참고 자료 줄로 만든다.
시장 전체를 보는 직원(MACRO_ROLES)에게는 금리·환율·물가도 붙인다.

가상 시각(as_of)이 있으면 그때까지 알 수 있었던 값만 쓴다. 조회에 실패해도 업무는 계속하고, 빠졌다는 사실만 결과에 남긴다.
"""

import logging
import re
from decimal import Decimal, InvalidOperation
from typing import Any

from frontier_core.clients.analytics import AnalyticsClient, AnalyticsClientError

logger = logging.getLogger(__name__)

MACRO_ROLES = ("cio", "market_analyst")
_INSTRUMENT = re.compile(r"(?<![A-Z0-9])(?:XKRX|XKOS|XNAS|XNYS|XASE|ARCX):[A-Z0-9]+(?:[.-][A-Z0-9]+)*")


def mentioned_instruments(text: str, limit: int) -> list[str]:
    return list(dict.fromkeys(_INSTRUMENT.findall(text)))[:limit]


def _number(value: Any) -> Decimal | None:
    try:
        return None if value is None else Decimal(str(value))
    except InvalidOperation:
        return None


def _percent(value: Any) -> str:
    number = _number(value)
    return "자료 없음" if number is None else f"{number * 100:+.1f}%"


def _money(value: Any, currency: str) -> str:
    number = _number(value)
    return "자료 없음" if number is None else f"{number.normalize():,f} {currency}"


def price_line(context: dict[str, Any]) -> str | None:
    indicators = context.get("indicators") or {}
    if not indicators.get("close"):
        return None
    ratio = _number(indicators.get("volume_vs_avg_20"))
    return (
        f"[시세] {context['name']}({context['instrument_id']}) {context['last_trade_date']} 종가 "
        f"{_money(indicators['close'], context['currency'])}, 수익률 1일 {_percent(indicators.get('return_1d'))}·"
        f"5일 {_percent(indicators.get('return_5d'))}·20일 {_percent(indicators.get('return_20d'))}, "
        f"60일 평균 대비 {_percent(indicators.get('close_vs_sma_60'))}, "
        f"거래량 20일 평균의 {'자료 없음' if ratio is None else f'{ratio:.1f}배'} "
        f"(출처: {context['data_source']}{', 합성 데이터' if context.get('synthetic') else ''})"
    )


def financial_line(context: dict[str, Any], report: dict[str, Any]) -> str:
    currency = report["currency"]
    return (
        f"[재무] {context['name']}({context['instrument_id']}) {report['period_end']} 결산 누적 {report['months']}개월"
        f"({'연결' if report['basis'] == 'consolidated' else '별도'}): "
        f"매출 {_money(report['revenue'], currency)}(전년 대비 {_percent(report['revenue_growth'])}), "
        f"영업이익 {_money(report['operating_income'], currency)}(전년 대비 {_percent(report['operating_income_growth'])}, "
        f"이익률 {_percent(report['operating_margin'])}), 순이익 {_money(report['net_income'], currency)}, "
        f"부채비율 {_percent(report['debt_ratio'])} (출처: {report['source']}, 공개: {report['available_at']})"
    )


def valuation_line(context: dict[str, Any], row: dict[str, Any]) -> str:
    per, pbr = _number(row.get("per")), _number(row.get("pbr"))
    scope = "시가총액" if row["company_wide"] else "보통주 시가총액"
    return (
        f"[가치평가] {context['name']}({context['instrument_id']}) {context['last_trade_date']} 종가 기준 "
        f"{scope} {_money(row['market_cap'], context['currency'])}, 유통 주식 {row['shares_outstanding']:,}주, "
        f"PER(최근 12개월) {'자료 없음' if per is None else f'{per:.2f}배'}, "
        f"PBR {'자료 없음' if pbr is None else f'{pbr:.2f}배'} "
        f"(주식 수 기준일: {row['shares_period_end']}, 출처: {row['shares_source']}, 공개: {row['shares_available_at']})"
    )


async def fetch_market_lines(
    client: AnalyticsClient, text: str, limit: int, include_synthetic: bool, request_id: str | None = None,
    as_of: str | None = None,
) -> tuple[list[str], dict[str, Any]]:
    """반환: (참고 자료 줄 목록, 업무 결과에 남길 정보)."""
    lines: list[str] = []
    used: list[str] = []
    status = "ok"
    for instrument_id in mentioned_instruments(text, limit):
        try:
            context = await client.market_context(instrument_id, as_of, include_synthetic, request_id)
            price = price_line(context)
            found = ([price] if price else []) + [financial_line(context, r) for r in context.get("financials") or []]
            if valuation := context.get("valuation"):
                found.append(valuation_line(context, valuation))
        except AnalyticsClientError as exc:
            if exc.status_code == 404:  # 모르는 종목
                continue
            logger.warning("market context unavailable: %s", exc)
            status = "unavailable"
            break
        except (KeyError, TypeError) as exc:
            logger.warning("market context has unexpected format: %s", type(exc).__name__)
            status = "unavailable"
            break
        if found:
            lines += found
            used.append(instrument_id)
    return lines, {"market_status": status, "market_instruments": used}


def macro_line(row: dict[str, Any]) -> str:
    value, change = _number(row["value"]), _number(row["change_30d"])
    if value is None:
        raise KeyError("value")
    detail = ""
    if row["yoy"] is not None:
        detail = f", 전년 대비 {_percent(row['yoy'])}"
    elif change is not None:
        detail = f", 30일 전보다 {change.normalize():+,f}"
    unit = "" if row["unit"] == "지수" else row["unit"]
    return (f"[경제지표] {row['name']} {value.normalize():,f}{unit}{detail} "
            f"(기준일: {row['date']}, 출처: {row['source']}{', 합성 데이터' if row['synthetic'] else ''})")


async def fetch_macro_lines(
    client: AnalyticsClient, include_synthetic: bool, request_id: str | None = None, as_of: str | None = None
) -> tuple[list[str], dict[str, Any]]:
    try:
        lines = [macro_line(r) for r in await client.macro(as_of, include_synthetic, request_id)]
    except (AnalyticsClientError, KeyError, TypeError) as exc:
        logger.warning("macro context unavailable: %s", exc)
        return [], {"macro_status": "unavailable"}
    return lines, {"macro_status": "ok"}
