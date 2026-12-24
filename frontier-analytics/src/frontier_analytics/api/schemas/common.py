"""여러 스키마가 함께 쓰는 형식: 금액 문자열, 반올림."""

from decimal import Decimal
from typing import Annotated

from pydantic import PlainSerializer



# Decimal 금액을 JSON에서 문자열로 내보낸다 (예: "70000", "190.25").
DecimalStr = Annotated[Decimal, PlainSerializer(lambda v: format(v.normalize(), "f"), return_type=str, when_used="json")]


def _round(value: Decimal | None, places: str = "0.000001") -> Decimal | None:
    return None if value is None else value.quantize(Decimal(places))
