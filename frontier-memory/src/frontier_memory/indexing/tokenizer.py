"""검색 색인용 토큰화. 한글은 문자 bigram, 영문·숫자는 단어 단위로 잘라 FTS(simple 설정)에 넣을 문자열을 만든다.

형태소 분석기(Kiwi)는 Linux ARM64 휠이 없어 보류했다(docs/TECH_STACK.md). 외부 의존성 없이 조사·어미 변화에도
부분 일치가 되도록 bigram을 사용한다.
"""

import re
import unicodedata

_HANGUL_RUN = re.compile(r"[가-힣]+")
_TOKEN_RUN = re.compile(r"[가-힣]+|[^\W_가-힣]+")


def tokenize(text: str) -> list[str]:
    text = unicodedata.normalize("NFKC", text).lower()
    tokens: list[str] = []
    for run in _TOKEN_RUN.findall(text):
        if _HANGUL_RUN.fullmatch(run) and len(run) > 1:
            tokens.extend(run[i : i + 2] for i in range(len(run) - 1))
        else:
            tokens.append(run)
    return tokens


def to_search_text(text: str) -> str:
    """저장용: 토큰을 공백으로 이어 붙인 문자열 (DB에서 to_tsvector('simple', ...) 적용)."""
    return " ".join(tokenize(text))


def to_websearch_query(text: str) -> str:
    """검색용: 중복 제거한 토큰을 OR로 묶은 websearch_to_tsquery 입력. 토큰이 없으면 빈 문자열."""
    return " or ".join(t for t in dict.fromkeys(tokenize(text)) if t != "or")
