"""뉴스·공시 순수 규칙: 제목 유사도(같은 사건 판정), 제목 속 종목 찾기, 공시 중요도 분류.

키워드·임계값은 초기값이다. 실제 데이터로 검증한 뒤 조정한다.
"""

import re
from collections.abc import Sequence

# 제목 글자쌍 유사도(Dice)가 이 값 이상이면 같은 사건의 기사로 본다
SAME_STORY = 0.6
# 이보다 짧은 종목명(대상, SK 등)은 일반 단어와 겹쳐 제목만으로 연결하지 않는다
MIN_NAME_LENGTH = 3

_BRACKETS = re.compile(r"\[[^\]]*\]|【[^】]*】")
_NON_WORD = re.compile(r"[\W_]+")
_CORRECTION = re.compile(r"\[[^\]]*정정[^\]]*\]")

# 업무로 만들 만한 공시 (분류, 제목에 들어 있는 말). 앞에 있는 것이 우선한다.
DISCLOSURE_CATEGORIES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("risk", ("횡령", "배임", "상장폐지", "거래정지", "관리종목", "불성실공시", "부도", "회생절차", "파산", "영업정지")),
    ("earnings", ("잠정)실적", "매출액또는손익구조", "사업보고서", "반기보고서", "분기보고서", "감사보고서")),
    ("capital", ("유상증자", "무상증자", "감자", "전환사채", "신주인수권부사채", "교환사채", "자기주식", "주식분할", "주식병합")),
    ("structure", ("합병", "회사분할", "분할결정", "영업양수", "영업양도", "최대주주변경", "타법인주식및출자증권", "공개매수")),
    ("contract", ("단일판매", "공급계약")),
    ("dividend", ("배당",)),
    ("legal", ("소송",)),
    ("inquiry", ("조회공시", "풍문또는보도")),
)

CAPITAL_DETAILS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("paid_capital_increase", ("유상증자", "유무상증자")),
    ("bonus_issue", ("무상증자",)),
    ("capital_reduction", ("감자",)),
    ("treasury_share_acquisition", ("자기주식취득",)),
    ("treasury_share_disposal", ("자기주식처분",)),
    ("treasury_share_retirement", ("자기주식소각",)),
    ("equity_linked_debt", ("전환사채", "신주인수권부사채", "교환사채")),
    ("stock_split", ("주식분할",)),
    ("reverse_stock_split", ("주식병합",)),
)


def normalized(title: str) -> str:
    return _NON_WORD.sub("", _BRACKETS.sub("", title)).lower()


def similarity(a: str, b: str) -> float:
    """정규화한 제목의 글자쌍 Dice 계수 (0~1)."""
    a, b = normalized(a), normalized(b)
    if a == b:
        return 1.0 if a else 0.0
    x, y = {a[i : i + 2] for i in range(len(a) - 1)}, {b[i : i + 2] for i in range(len(b) - 1)}
    return 2 * len(x & y) / (len(x) + len(y)) if x and y else 0.0


def is_correction(title: str) -> bool:
    return bool(_CORRECTION.search(title))


def same_story(kind: str, title: str, other: str) -> bool:
    """공시는 정기 보고서처럼 제목이 비슷해도 다른 건이므로, 정정 공시가 원 공시와 제목이 같을 때만 묶는다."""
    if kind == "disclosure":
        return is_correction(title) and normalized(title) == normalized(other)
    return similarity(title, other) >= SAME_STORY


def disclosure_category(title: str) -> str | None:
    compact = "".join(title.split())
    return next((name for name, words in DISCLOSURE_CATEGORIES if any(w in compact for w in words)), None)


def capital_detail(title: str) -> str | None:
    compact = normalized(title).replace("ㆍ", "")
    return next((name for name, words in CAPITAL_DETAILS if any(w in compact for w in words)), None)


def is_paid_capital_decision(title: str) -> bool:
    """공시한 회사의 유상증자 원결정만 신호에 쓴다. 자회사 공시, 정정·첨부와 철회는 제외한다."""
    compact = normalized(title).replace("ㆍ", "")
    return (
        not is_correction(title) and "[첨부추가]" not in title
        and not any(word in title for word in ("철회", "취소"))
        and not any(word in compact for word in ("자회사의주요경영사항", "종속회사의주요경영사항"))
        and any(word in compact for word in ("유상증자결정", "유무상증자결정"))
    )


def find_instruments(title: str, names: Sequence[tuple[str, str]]) -> list[str]:
    """제목에 나오는 종목. names는 (종목명, 종목 ID). 긴 이름부터 찾고 찾은 자리는 지워 '삼성전자우'가 '삼성전자'로도 잡히지 않게 한다."""
    found: list[str] = []
    for name, instrument_id in sorted(names, key=lambda n: -len(n[0])):
        if len(name) < MIN_NAME_LENGTH or name not in title:
            continue
        # 앞에 글자가 붙으면 다른 단어의 일부다. 뒤에는 조사가 붙을 수 있어 영문·숫자만 막는다.
        title, count = re.subn(rf"(?<!\w){re.escape(name)}(?![A-Za-z0-9])", "\0", title)
        if count:
            found.append(instrument_id)
    return found
