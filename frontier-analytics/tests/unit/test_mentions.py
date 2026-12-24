"""문장에서 종목 찾기 테스트: 이름·코드·별칭, 겹치는 이름, 일반 낱말과의 구분."""

import pytest

from frontier_analytics.instruments.mentions import Row, find_mentions

ROWS = [
    Row("XKRX:005930", "005930", "삼성전자"), Row("XKRX:005935", "005935", "삼성전자우"), Row("XKRX:000660", "000660", "SK하이닉스"),
    Row("XKRX:034730", "034730", "SK"), Row("XKRX:001680", "001680", "대상"), Row("XKRX:000270", "000270", "기아"),
    Row("XNAS:AAPL", "AAPL", "Apple Inc."), Row("XNYS:PBR", "PBR", "Petrobras"), Row("XNYS:F", "F", "Ford Motor Co"),
]


@pytest.mark.parametrize("text, expected", [
    ("삼성전자 어때?", ["XKRX:005930"]),
    ("그럼 하이닉스랑 삼성전자를 비교하면?", ["XKRX:000660", "XKRX:005930"]),
    ("SK하이닉스 실적", ["XKRX:000660"]),
    ("SK는 어때", ["XKRX:034730"]),
    ("삼성전자우는?", ["XKRX:005935"]),
    ("XKRX:005930 분석하고 000660도", ["XKRX:005930", "XKRX:000660"]),
    ("애플 분기 실적, apple 공시", ["XNAS:AAPL"]),
    ("AAPL 전망", ["XNAS:AAPL"]),
    ("투자 대상을 골라줘", []),
    ("PBR이 낮은 종목", []),
    ("기아의 이번 분기", ["XKRX:000270"]),
    ("기아자동차부품", []),
    ("시장 어때?", []),
])
def test_find_mentions(text, expected):
    assert find_mentions(text, ROWS, 5) == expected


def test_limit_keeps_first_mentions():
    assert find_mentions("기아, 삼성전자, SK하이닉스", ROWS, 2) == ["XKRX:000270", "XKRX:005930"]
