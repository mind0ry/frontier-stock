"""증권사 인터페이스. 주문마다 우리가 정한 client_order_id를 보내고, 결과가 불확실하면 그 번호로 조회해 대조한다."""

import uuid
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from typing import Protocol


class BrokerRejected(Exception):
    """증권사가 주문을 명확히 거절함. 주문은 존재하지 않는다."""


class BrokerUnavailable(Exception):
    """응답을 받지 못함. 주문이 접수됐는지 알 수 없다."""


@dataclass(frozen=True)
class NewOrder:
    client_order_id: str
    account_id: uuid.UUID
    instrument_id: str
    side: str
    quantity: int
    limit_price: Decimal | None
    # 검증에 쓴 최근 가격. 시뮬레이션 체결가의 기준이며 실제 증권사에는 필요 없다
    market_price: Decimal
    # 20일 평균 거래량. 시뮬레이션의 체결 가능 수량 계산에만 쓴다. None이면 확인하지 못함
    avg_volume: Decimal | None = None


@dataclass(frozen=True)
class BrokerFill:
    fill_id: str
    quantity: int
    price: Decimal
    fee: Decimal
    tax: Decimal
    filled_at: datetime


@dataclass(frozen=True)
class BrokerOrder:
    # open | filled | cancelled
    status: str
    fills: list[BrokerFill] = field(default_factory=list)
    # 우리가 요청하지 않은 취소의 이유 (당일 주문 만료 등)
    reason: str | None = None


@dataclass(frozen=True)
class Balance:
    cash: Decimal
    positions: dict[str, int]


class Broker(Protocol):
    def open_account(self, account_id: uuid.UUID, cash: Decimal) -> None: ...

    def submit(self, order: NewOrder) -> None:
        """접수되면 반환한다. BrokerRejected 또는 BrokerUnavailable을 던질 수 있다."""

    def get_order(self, client_order_id: str) -> BrokerOrder | None:
        """None은 증권사에 그 주문이 없다는 뜻이다. 조회 실패는 BrokerUnavailable."""

    def cancel(self, client_order_id: str) -> None: ...

    def balance(self, account_id: uuid.UUID) -> Balance: ...
