"""Analytics에 저장된 실제 OpenDART·SEC 공시·재무를 Memory 공용 참고 문서로 적재한다."""

import argparse
import json
import re
import sys
from collections import Counter
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[2]
KST = ZoneInfo("Asia/Seoul")
EASTERN = ZoneInfo("America/New_York")
DART_VIEWER = "https://dart.fss.or.kr/dsaf001/main.do"
SEC_ARCHIVES = "https://www.sec.gov/Archives/edgar/data"
DART_NUMBER = re.compile(r"[0-9]{14}")
SEC_NUMBER = re.compile(r"[0-9]{10}-[0-9]{2}-[0-9]{6}")
SERVICES = {"analytics": 8002, "memory": 8003}
ACCOUNT_NAMES = {"revenue": "매출액", "operating_income": "영업이익", "net_income": "당기순이익",
                 "assets": "자산", "liabilities": "부채", "equity": "자본"}


def api_tokens(path):
    names = {f"{service.upper()}_API_TOKEN": service for service in SERVICES}
    result = {}
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        key, sep, value = line.partition("=")
        if sep and key.strip() in names:
            result[names[key.strip()]] = value.strip().strip("\"'")
    if any(not result.get(service) for service in SERVICES):
        raise ValueError("로컬 환경 파일의 ANALYTICS_API_TOKEN과 MEMORY_API_TOKEN을 확인하세요.")
    return result


def request(service, tokens, path, *, params=None, body=None):
    url = f"http://127.0.0.1:{SERVICES[service]}/api/v1/{path}"
    if params:
        url += f"?{urlencode(params)}"
    headers = {"Authorization": f"Bearer {tokens[service]}", "Content-Type": "application/json"}
    req = Request(url, data=None if body is None else json.dumps(body).encode(), headers=headers)
    try:
        with urlopen(req, timeout=60) as response:
            return response.status, json.load(response)
    except HTTPError as exc:
        raise RuntimeError(f"{service} {path}: HTTP {exc.code}") from None
    except URLError:
        raise RuntimeError(f"{service} {path}: 로컬 API 연결 실패") from None


def disclosure(row, instrument_id, source):
    # 실제 공시의 제목과 날짜만 옮긴다. 원문·개인 정보·해석은 복사하지 않는다.
    if row["source"] != source or row["synthetic"] or not row["category"]:
        return None
    link = urlsplit(row["url"])
    address = f"{link.scheme}://{link.netloc}{link.path}"
    if source == "opendart":
        if address != DART_VIEWER or not re.fullmatch(r"rcpNo=[0-9]{14}", link.query):
            return None
        number, source_ref, market_tz = link.query[6:], f"{address}?{link.query}", KST
    else:
        number = link.path.rsplit("/", 1)[-1].removesuffix("-index.htm")
        if not SEC_NUMBER.fullmatch(number) or not re.fullmatch(
                rf"{re.escape(SEC_ARCHIVES)}/[0-9]{{1,10}}/{number.replace('-', '')}/{number}-index\.htm", address):
            return None
        source_ref, market_tz = address, EASTERN
    received = datetime.fromisoformat(row["published_at"]).astimezone(market_tz).date()
    return {
        "title": row["title"], "source_ref": source_ref, "published_at": row["published_at"],
        "observed_at": row["observed_at"],
        "text": f"{row['title']}\n종목 {instrument_id}, 공시 접수일 {received}, 접수번호 {number}",
        "metadata": {"instrument_id": instrument_id, "category": row["category"], "date_only": row["date_only"],
                     "case_id": row["case_id"], "available_at": row["available_at"]},
    }


def financial(row, instrument, observed_at, source):
    number = row["report_id"]
    if row["source"] != source:
        return None
    if source == "opendart":
        if not DART_NUMBER.fullmatch(number):
            return None
        source_ref = f"{DART_VIEWER}?rcpNo={number}"
    else:
        cik = str(instrument["external_ids"].get("sec_edgar", ""))
        if not re.fullmatch(r"[0-9]{1,10}", cik) or not SEC_NUMBER.fullmatch(number):
            return None
        source_ref = f"{SEC_ARCHIVES}/{int(cik)}/{number.replace('-', '')}/{number}-index.htm"
    instrument_id = instrument["instrument_id"]
    title = f"{instrument['name']} {row['period_end']} 재무제표 주요계정"
    basis = "연결" if row["basis"] == "consolidated" else "별도"
    accounts = [f"{label} {Decimal(row[key]):,f}" for key, label in ACCOUNT_NAMES.items() if row[key] is not None]
    text = (f"{title}\n종목 {instrument_id}, 접수번호 {number}\n"
            f"{basis}재무제표, 손익 {row['months']}개월 누적, 단위 {row['currency']}\n" + "\n".join(accounts))
    return {
        "title": title, "source_ref": source_ref, "text": text, "observed_at": observed_at,
        "metadata": {"instrument_id": instrument_id, "basis": row["basis"], "period_end": row["period_end"],
                     "currency": row["currency"], "available_at": row["available_at"]},
    }


def disclosures(tokens, instrument_id, limit, as_of):
    for offset in range(0, limit, 500):
        page_size = min(500, limit - offset)
        _, page = request("analytics", tokens, "news", params={"instrument_id": instrument_id, "kind": "disclosure",
                          "include_synthetic": "false", "limit": page_size, "offset": offset, "as_of": as_of})
        yield from page
        if len(page) < page_size:
            break


def seed(tokens, instrument_id, news_limit, financial_limit, source):
    _, instrument = request("analytics", tokens, f"instruments/{instrument_id}")
    _, reports = request("analytics", tokens, f"instruments/{instrument_id}/financials", params={
        "include_synthetic": "false", "limit": financial_limit})
    observed_at = datetime.now(timezone.utc).isoformat()
    news = disclosures(tokens, instrument_id, news_limit, observed_at)
    counts = Counter()
    for document in [*(disclosure(row, instrument_id, source) for row in news),
                     *(financial(row, instrument, observed_at, source) for row in reports)]:
        if document is not None:
            status, _ = request("memory", tokens, "documents", body={
                **document, "namespace": "shared", "source": source, "mode": "general"})
            counts[status] += 1
    return counts


def main():
    parser = argparse.ArgumentParser(description="실제 OpenDART·SEC 자료를 로컬 Memory에 적재")
    parser.add_argument("instruments", nargs="+", metavar="종목ID")
    parser.add_argument("--env-file", type=Path, default=ROOT / ".env")
    parser.add_argument("--provider", choices=("opendart", "sec_edgar"), default="opendart")
    parser.add_argument("--news-limit", type=int, default=2000)
    parser.add_argument("--financial-limit", type=int, default=16)
    args = parser.parse_args()
    if not (1 <= args.news_limit <= 10_000 and 1 <= args.financial_limit <= 40):
        parser.error("공시는 1~10000, 재무는 1~40건 범위로 요청하세요.")
    pattern = (r"(?:XKRX|XKOS):[0-9]{6}" if args.provider == "opendart"
               else r"(?:XNAS|XNYS|XASE|ARCX):[A-Z0-9.-]{1,20}")
    if any(not re.fullmatch(pattern, instrument) for instrument in args.instruments):
        parser.error("공급자와 종목 ID를 확인하세요. 예: OpenDART XKRX:005930, SEC XNAS:AAPL")
    try:
        tokens = api_tokens(args.env_file)
        totals = Counter()
        for instrument in dict.fromkeys(args.instruments):
            counts = seed(tokens, instrument, args.news_limit, args.financial_limit, args.provider)
            totals.update(counts)
            print(f"{instrument}: 신규 {counts[201]}건, 기존 {counts[200]}건", flush=True)
        print(f"{args.provider} 참고 문서 합계: 신규 {totals[201]}건, 기존 {totals[200]}건")
    except (OSError, RuntimeError, ValueError) as exc:
        print(exc, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
