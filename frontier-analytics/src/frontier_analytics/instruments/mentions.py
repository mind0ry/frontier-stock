"""문장에서 종목 찾기: 사람이 쓴 질문에 나온 종목 ID·코드·이름·별칭을 종목 마스터와 맞춘다.

글자만 비교하는 규칙이라 뜻은 모른다. 이름이 겹치면 긴 이름을 고르고, 짧은 이름은 낱말로 떨어져 있을 때만 인정한다.
"""

import re
from collections.abc import Iterable
from typing import NamedTuple

from sqlalchemy import select
from sqlalchemy.orm import Session

from frontier_analytics.instruments.models import Instrument

# 정식 이름과 다르게 부르는 말. 종목 마스터에 있는 종목만 결과에 나온다
ALIASES = {
    "하이닉스": "XKRX:000660", "삼전": "XKRX:005930", "네이버": "XKRX:035420", "현대자동차": "XKRX:005380",
    "엘지에너지솔루션": "XKRX:373220",
    "애플": "XNAS:AAPL", "엔비디아": "XNAS:NVDA", "테슬라": "XNAS:TSLA", "마이크로소프트": "XNAS:MSFT", "아마존": "XNAS:AMZN",
    "구글": "XNAS:GOOGL", "알파벳": "XNAS:GOOGL", "넷플릭스": "XNAS:NFLX", "브로드컴": "XNAS:AVGO",
}
# 회사 이름이지만 질문에서는 보통 다른 뜻으로 쓰는 말. 이런 종목은 코드로 물어야 한다
COMMON_WORDS = {"대상", "전방", "신원", "국보"}
# 미국 종목 코드와 글자가 같은 투자 용어
COMMON_CODES = {"PER", "PBR", "ROE", "EPS", "ETF", "CEO", "CIO", "GDP", "CPI", "USD", "KRW", "NOW", "ALL", "ANY", "ARE", "FOR"}
_SUFFIX = re.compile(r"(?:,?\s+(?:inc|corp|corporation|co|company|ltd|plc|holdings|class [a-c]|common stock)\.?)+$", re.IGNORECASE)
_WORD = "0-9A-Za-z가-힣"
# 짧은 이름 뒤에 붙을 수 있는 조사. 그 밖의 글자가 이어지면 다른 낱말로 본다
_PARTICLE = r"(?:은|는|이|가|을|를|의|와|과|도|만|에|로|랑|이랑|하고|보다|으로|에서|에는|부터|까지|처럼)?"


class Row(NamedTuple):
    instrument_id: str
    symbol: str
    name: str


def _name_spans(text: str, name: str) -> list[tuple[int, int]]:
    word = re.escape(name)
    if len(name) <= 3 or name.isascii():
        pattern = rf"(?<![{_WORD}]){word}(?={_PARTICLE}(?![{_WORD}]))"
    else:
        pattern = word
    return [m.span() for m in re.finditer(pattern, text, re.IGNORECASE)]


def find_mentions(text: str, rows: Iterable[Row], limit: int) -> list[str]:
    """문장에 나온 순서대로 종목 ID를 돌려준다."""
    rows = list(rows)
    known = {r.instrument_id for r in rows}
    found: list[tuple[int, int, str]] = []
    for r in rows:
        code = rf"(?<![A-Za-z0-9]){re.escape(r.instrument_id)}(?![A-Za-z0-9])"
        found += [(*m.span(), r.instrument_id) for m in re.finditer(code, text)] \
            if r.instrument_id in text else []
        # 코드: 국내는 6자리, 미국은 대문자 세 글자 이상만
        if r.symbol in text and len(r.symbol) >= 3 and r.symbol not in COMMON_CODES:
            found += [(*m.span(), r.instrument_id) for m in re.finditer(rf"(?<![A-Za-z0-9.,]){re.escape(r.symbol)}(?![A-Za-z0-9])", text)]
        name = _SUFFIX.sub("", r.name.strip())
        if len(name) >= 2 and name not in COMMON_WORDS and name.upper() not in COMMON_CODES and name.lower() in text.lower():
            found += [(*span, r.instrument_id) for span in _name_spans(text, name)]
    for alias, instrument_id in ALIASES.items():
        if instrument_id in known:
            found += [(*span, instrument_id) for span in _name_spans(text, alias)]
    # 긴 이름부터 자리를 차지해 "SK하이닉스"에서 "SK"나 "하이닉스"를 따로 세지 않는다
    taken: list[tuple[int, int, str]] = []
    for start, end, instrument_id in sorted(found, key=lambda f: (f[0] - f[1], f[0], f[2])):
        if all(end <= s or start >= e for s, e, _ in taken):
            taken.append((start, end, instrument_id))
    return list(dict.fromkeys(i for _, _, i in sorted(taken)))[:limit]


def mentioned_instruments(session: Session, text: str, limit: int) -> list[Instrument]:
    rows = [Row(*r) for r in session.execute(
        select(Instrument.instrument_id, Instrument.symbol, Instrument.name).where(Instrument.is_active.is_(True)))]
    ids = find_mentions(text, rows, limit)
    by_id = {i.instrument_id: i for i in session.scalars(select(Instrument).where(Instrument.instrument_id.in_(ids)))} if ids else {}
    return [by_id[i] for i in ids]
