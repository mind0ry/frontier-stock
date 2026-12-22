"""백테스트 현금배당: 배당락일 직전 보유량으로 지급액을 확정하고 지급 가능일에만 사용할 수 있게 한다."""

from bisect import bisect_left
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True)
class Dividend:
    ex_date: str
    credit_date: str
    amount_per_share: Decimal


class DividendLedger:
    def __init__(self, calendar: Sequence[str], dividends: Mapping[str, Sequence[Dividend]] | None):
        self.entitlements: dict[str, list[tuple[str, str, Decimal]]] = defaultdict(list)
        self.pending: dict[str, Decimal] = defaultdict(Decimal)
        self.total = Decimal(0)
        for instrument, events in (dividends or {}).items():
            for item in events:
                # 구간 시작 전에 이미 배당락이 지났다면 초기 현금 계좌에는 권리가 없다.
                if not calendar or item.ex_date < calendar[0]:
                    continue
                ex_index = bisect_left(calendar, item.ex_date)
                pay_index = bisect_left(calendar, item.credit_date, lo=ex_index)
                if pay_index < len(calendar):
                    self.entitlements[calendar[ex_index]].append((instrument, calendar[pay_index], item.amount_per_share))

    def release(self, day: str, shares: Mapping[str, int]) -> Decimal:
        """당일 매매 전에 권리와 현금 지급을 처리한다."""
        for instrument, pay_day, per_share in self.entitlements.pop(day, ()):
            self.pending[pay_day] += shares[instrument] * per_share
        paid = self.pending.pop(day, Decimal(0))
        self.total += paid
        return paid
