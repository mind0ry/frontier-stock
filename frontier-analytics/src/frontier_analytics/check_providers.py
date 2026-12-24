"""공급자 연결 점검 명령: 설정된 실제 공급자를 한 번씩 호출해 결과를 출력한다. DB에 쓰지 않고 키 값도 출력하지 않는다.

실행: python -m frontier_analytics.check_providers [--env-file ../.env] [--provider sec_edgar] (실패가 있으면 종료 코드 1)
"""

import argparse
import logging
import pathlib
import sys
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from frontier_analytics.config import Settings
from frontier_analytics.errors import DomainError
from frontier_analytics.providers.base import ProviderError
from frontier_analytics.providers.registry import REAL_PROVIDERS, get_provider, is_configured

# .env에서 읽을 항목 (DB 비밀번호 등 다른 값은 읽지 않는다)
KEYS = ("KIS_APP_KEY", "KIS_APP_SECRET", "KIS_ENV", "OPENDART_API_KEY", "NEWS_RSS_FEEDS", "SEC_USER_AGENT", "ECOS_API_KEY",
        "FRED_API_KEY", "DATA_GO_KR_API_KEY")


def read_env(path: str) -> dict[str, str]:
    values = {}
    for line in pathlib.Path(path).read_text(encoding="utf-8-sig").splitlines():
        key, sep, value = line.partition("=")
        if sep and key.strip() in KEYS and value.strip():
            values[key.strip().lower()] = value.strip().strip("\"'")
    return values


def check(name: str, settings: Settings) -> str:
    today = datetime.now(ZoneInfo("Asia/Seoul")).date()
    if name == "kis":
        provider = get_provider(name, settings, "daily_bars")
        bars = provider.fetch_daily_bars("XKRX:005930", today - timedelta(days=14), today)
        if not bars:
            raise ProviderError("kis: no daily bars returned")
        us = provider.fetch_daily_bars("XNAS:AAPL", today - timedelta(days=14), today)
        if not us:
            raise ProviderError("kis: no US daily bars returned")
        return f"삼성전자 일봉 {len(bars)}건, 최근 {bars[-1].trade_date}, 애플 일봉 {len(us)}건, 종목 {len(provider.list_instruments())}개"
    if name == "data_go_kr":
        provider = get_provider(name, settings, "market_bars")
        for back in range(1, 11):
            if rows := provider.fetch_market_day(today - timedelta(days=back)):
                stocks = sum(r.asset_type == "stock" for r in rows)
                return f"{today - timedelta(days=back)} 주식 {stocks}종목, ETF {len(rows) - stocks}종목"
        raise ProviderError("data_go_kr: no prices in the last 10 days")
    if "macro" in REAL_PROVIDERS[name].datasets:
        points = get_provider(name, settings, "macro").fetch_macro(today - timedelta(days=70), today)
        found = {p.series_id: p for p in points}
        if not found:
            raise ProviderError(f"{name}: no observations returned")
        return "최근 값 " + ", ".join(f"{k} {p.value} ({p.day})" for k, p in found.items())
    records = get_provider(name, settings, "news").fetch_news(today - timedelta(days=3), today, ["XNAS:AAPL"])
    summary = f"최근 3일 {len(records)}건"
    if "financials" in REAL_PROVIDERS[name].datasets:
        target = "XKRX:005930" if name == "opendart" else "XNAS:AAPL"
        reports = get_provider(name, settings, "financials").fetch_financials([target], today - timedelta(days=400))
        if not reports:
            raise ProviderError(f"{name}: no financial reports returned for {target}")
        summary += f", {target} 재무 보고서 {len(reports)}건 (최근 결산 {max(r.period_end for r in reports)})"
        shares = sum(r.shares_outstanding is not None for r in reports)
        summary += f", 유통 주식 수 포함 {shares}건"
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description="실제 데이터 공급자 연결 점검")
    parser.add_argument("--env-file", help="키를 읽을 .env 경로 (생략하면 환경변수)")
    parser.add_argument("--provider", choices=REAL_PROVIDERS, help="지정한 공급자 한 곳만 점검")
    args = parser.parse_args()
    logging.getLogger("httpx").setLevel(logging.WARNING)
    settings = Settings(**(read_env(args.env_file) if args.env_file else {}))
    if args.provider and not is_configured(args.provider, settings):
        print(f"[실패] {args.provider}: 설정 없음")
        return 1
    names = (args.provider,) if args.provider else REAL_PROVIDERS
    failed = False
    for name in names:
        if not is_configured(name, settings):
            print(f"[건너뜀] {name}: 설정 없음")
            continue
        try:
            print(f"[정상] {name}: {check(name, settings)}")
        except (ProviderError, DomainError) as exc:
            failed = True
            print(f"[실패] {name}: {exc}")
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
