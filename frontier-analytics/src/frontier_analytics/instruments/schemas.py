"""종목 API 스키마와 허용 값(거래소 MIC, 통화, 자산 유형), instrument_id 생성 규칙."""

from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

# 거래소 MIC 코드: 유가증권(XKRX), 코스닥(XKOS), 뉴욕(XNYS), 나스닥(XNAS), NYSE American(XASE), NYSE Arca(ARCX)
Exchange = Literal["XKRX", "XKOS", "XNYS", "XNAS", "XASE", "ARCX"]
Currency = Literal["KRW", "USD"]
AssetType = Literal["stock", "etf", "index", "etn", "reit"]

EXCHANGE_CURRENCY: dict[str, str] = {"XKRX": "KRW", "XKOS": "KRW", "XNYS": "USD", "XNAS": "USD", "XASE": "USD", "ARCX": "USD"}


def make_instrument_id(exchange: str, symbol: str) -> str:
    return f"{exchange}:{symbol.upper()}"


class InstrumentUpsert(BaseModel):
    exchange: Exchange
    symbol: str = Field(min_length=1, max_length=20, pattern=r"^[A-Za-z0-9.\-]+$")
    name: str = Field(min_length=1, max_length=200)
    currency: Currency | None = None
    asset_type: AssetType = "stock"
    is_active: bool = True
    listed_on: date | None = None
    delisted_on: date | None = None
    external_ids: dict[str, Any] = Field(default_factory=dict)
    source: str = Field(min_length=1, max_length=50)

    @model_validator(mode="after")
    def _currency_matches_exchange(self):
        expected = EXCHANGE_CURRENCY[self.exchange]
        if self.currency is None:
            self.currency = expected
        elif self.currency != expected:
            raise ValueError(f"{self.exchange} trades in {expected}")
        return self

    @property
    def instrument_id(self) -> str:
        return make_instrument_id(self.exchange, self.symbol)


class InstrumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    instrument_id: str
    exchange: Exchange
    symbol: str
    name: str
    currency: Currency
    asset_type: AssetType
    is_active: bool
    listed_on: date | None
    delisted_on: date | None
    external_ids: dict[str, Any]
    source: str
    updated_at: datetime
