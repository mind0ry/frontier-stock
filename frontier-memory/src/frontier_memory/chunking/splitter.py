"""문서 청크 분할 (순수 함수): 문단 경계를 우선하고, 긴 문단은 문장·글자 단위로 나눈다. 인접 청크는 일부 겹치게 해 문맥을 잇는다.

반환하는 위치(start, end)는 원문 문자 오프셋이라 출처 표시·하이라이트에 쓸 수 있다.
"""

import re
from dataclasses import dataclass

DEFAULT_MAX_CHARS = 800
DEFAULT_OVERLAP = 100
_SENTENCE_END = re.compile(r"(?<=[.!?。])\s+|(?<=다\.)\s+|\n")


@dataclass(frozen=True)
class Chunk:
    seq: int
    start: int
    end: int
    content: str


def _segments(text: str, max_chars: int) -> list[tuple[int, int]]:
    """문단 → (너무 길면) 문장 → (그래도 길면) 고정 길이로 나눈 구간 목록."""
    segments: list[tuple[int, int]] = []
    for para in re.finditer(r"[^\n]+(?:\n(?!\n)[^\n]+)*", text):
        start, end = para.span()
        if end - start <= max_chars:
            segments.append((start, end))
            continue
        cursor = start
        for match in _SENTENCE_END.finditer(text, start, end):
            if match.end() - cursor >= max_chars // 2:
                segments.append((cursor, match.start()))
                cursor = match.end()
        segments.append((cursor, end))
    # 여전히 긴 구간은 고정 길이로 자른다
    result: list[tuple[int, int]] = []
    for start, end in segments:
        while end - start > max_chars:
            result.append((start, start + max_chars))
            start += max_chars
        if end > start:
            result.append((start, end))
    return result


def split(text: str, max_chars: int = DEFAULT_MAX_CHARS, overlap: int = DEFAULT_OVERLAP) -> list[Chunk]:
    if max_chars < 50 or not 0 <= overlap < max_chars:
        raise ValueError("require max_chars >= 50 and 0 <= overlap < max_chars")
    chunks: list[Chunk] = []
    cur_start: int | None = None
    cur_end = 0
    for start, end in _segments(text, max_chars):
        if cur_start is None:
            cur_start, cur_end = start, end
        elif end - cur_start <= max_chars:
            cur_end = end
        else:
            chunks.append(Chunk(len(chunks), cur_start, cur_end, text[cur_start:cur_end].strip()))
            # 다음 청크는 앞 청크 끝부분(overlap)부터 시작하되 새 구간 시작을 넘지 않는다
            cur_start = max(min(start, cur_end - overlap), chunks[-1].start + 1)
            cur_end = end
    if cur_start is not None:
        chunks.append(Chunk(len(chunks), cur_start, cur_end, text[cur_start:cur_end].strip()))
    return [c for c in chunks if c.content]
