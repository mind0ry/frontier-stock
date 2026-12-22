"""OpenDART 주요계정 해석: 고유번호 목록(corpCode.xml)과 다중회사 주요계정(fnlttMultiAcnt) 응답을 FinancialReport로 바꾼다.

규격: https://opendart.fss.or.kr/guide/detail.do?apiGrpCd=DS003&apiId=2019017 . 분기 보고서의 손익은 당기 3개월(thstrm_amount)과
누적(thstrm_add_amount)이 따로 온다. 누적값이 없으면 1분기만 3개월 값을 쓰고, 그 밖에는 추측하지 않고 비운다.
"""

import io
import re
import xml.etree.ElementTree as ET
import zipfile
from collections import defaultdict
from collections.abc import Iterable, Mapping
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from zoneinfo import ZoneInfo

from frontier_analytics.fundamentals.models import FinancialReport
from frontier_analytics.providers.base import ProviderError

KST = ZoneInfo("Asia/Seoul")
# 보고서 코드 → 누적 개월 수
REPORTS = {"11013": 3, "11012": 6, "11014": 9, "11011": 12}
_ACCOUNTS = {"매출액": "revenue", "수익": "revenue", "영업수익": "revenue", "영업이익": "operating_income",
             "당기순이익": "net_income", "자산총계": "assets", "부채총계": "liabilities", "자본총계": "equity"}
_DATE = re.compile(r"(\d{4})\.(\d{2})\.(\d{2})")


def parse_corp_codes(data: bytes) -> dict[str, str]:
    """상장사의 종목코드 → 고유번호. 키 오류 등이면 ZIP이 아니라 오류 문서가 온다."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            root = ET.fromstring(archive.read(archive.namelist()[0]))
    except (zipfile.BadZipFile, IndexError, ET.ParseError):
        status = re.search(rb"<status>(\d{3})</status>", data[:2000])
        raise ProviderError(f"opendart: corp code file failed (status {status[1].decode() if status else 'unknown'})") from None
    codes = {}
    for item in root.iter("list"):
        symbol, code = (item.findtext("stock_code") or "").strip(), (item.findtext("corp_code") or "").strip()
        if symbol and code:
            codes[symbol] = code
    if not codes:
        raise ProviderError("opendart: corp code file has no listed companies (format changed?)")
    return codes


def _amount(value: object) -> Decimal | None:
    text = str(value or "").replace(",", "").strip()
    if text in ("", "-"):
        return None
    try:
        return Decimal(text)
    except InvalidOperation:
        raise ProviderError("opendart: unexpected amount format") from None


def parse_share_count(rows: Iterable[dict], report: FinancialReport) -> tuple[int, bool] | None:
    """같은 접수번호·결산일의 보통주 유통 수량과 보통주가 전체 유통 주식인지 반환한다."""
    ordinary, total = set(), set()
    for row in rows:
        if row.get("rcept_no") != report.report_id or row.get("stlm_dt") != report.period_end.isoformat():
            continue
        kind = re.sub(r"\s", "", row.get("se") or "")
        if kind not in ("보통주", "보통주식", "합계"):
            continue
        count = _amount(row.get("distb_stock_co"))
        if count is not None and count.is_finite() and 0 < count < 2**63 and count == count.to_integral_value():
            (total if kind == "합계" else ordinary).add(int(count))
    if len(ordinary) != 1:
        return None
    shares = ordinary.pop()
    return shares, total == {shares}


def parse_accounts(rows: Iterable[dict], instruments: Mapping[str, str], now: datetime) -> list[FinancialReport]:
    """instruments: 종목코드 → 종목 ID. 연결재무제표가 있으면 연결, 없으면 별도를 쓴다."""
    groups: dict[tuple[str, str], dict[str, list[dict]]] = defaultdict(lambda: defaultdict(list))
    for row in rows:
        try:
            groups[(row["stock_code"].strip(), row["rcept_no"])][row["fs_div"]].append(row)
        except (KeyError, AttributeError, TypeError) as exc:
            raise ProviderError(f"opendart: unexpected account row ({type(exc).__name__})") from None
    result = []
    for (symbol, number), by_basis in groups.items():
        if symbol not in instruments:
            continue
        basis = "CFS" if "CFS" in by_basis else "OFS"
        report = _report(by_basis[basis], instruments[symbol], number, basis, now)
        if report is not None:
            result.append(report)
    return result


def _report(rows: list[dict], instrument_id: str, number: str, basis: str, now: datetime) -> FinancialReport | None:
    values: dict[str, Decimal] = {}
    prior: dict[str, Decimal] = {}
    period_end = None
    try:
        months = REPORTS[rows[0]["reprt_code"]]
        for row in rows:
            name = _ACCOUNTS.get(re.sub(r"\(.*?\)|\s", "", row["account_nm"]))
            if name is None or name in values:
                continue
            if row["sj_div"] == "BS":
                current, before = _amount(row["thstrm_amount"]), None
                if found := _DATE.findall(row.get("thstrm_dt") or ""):
                    period_end = date(*map(int, found[-1]))
            elif months == 12:
                current, before = _amount(row["thstrm_amount"]), _amount(row.get("frmtrm_amount"))
            else:
                current, before = _amount(row.get("thstrm_add_amount")), _amount(row.get("frmtrm_add_amount"))
                if current is None and months == 3:
                    current, before = _amount(row["thstrm_amount"]), _amount(row.get("frmtrm_amount"))
            if current is not None:
                values[name] = current
            if before is not None:
                prior[name] = before
        # 접수번호 앞 8자리가 접수일이다. 시각은 모르므로 그날이 끝나야 알 수 있었던 것으로 본다
        received = datetime.strptime(number[:8], "%Y%m%d").replace(tzinfo=KST)
        currency = (rows[0].get("currency") or "KRW").strip()
    except (KeyError, TypeError, ValueError) as exc:
        raise ProviderError(f"opendart: unexpected account row ({type(exc).__name__})") from None
    if period_end is None or not values:
        return None
    return FinancialReport(
        instrument_id=instrument_id, source="opendart", report_id=number, period_end=period_end, months=months,
        basis="consolidated" if basis == "CFS" else "separate", currency=currency, values=values, prior=prior,
        available_at=max(received, min(now, received + timedelta(days=1))), observed_at=now)
