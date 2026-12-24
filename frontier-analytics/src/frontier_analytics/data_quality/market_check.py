"""전 종목 시세 점검: 최근 거래일의 일봉이 "늦지 않았지만 틀린" 경우를 찾는다. 읽기만 하며 아무것도 고치지 않는다.

- count_drop: 그날 일봉이 있는 종목 수가 앞선 날들의 평균보다 3% 넘게 적다 (일부만 받았거나 공급자 오류).
- bad_prices: 시가·종가가 고가와 저가 사이를 벗어남 (0 이하의 가격과 고가 < 저가는 DB 제약이 저장할 때 막는다).
- big_moves: 분할·권리락을 반영하고도 하루에 31% 넘게 움직인 국내 주식 (가격제한폭은 30%). 반영하지 못한 분할이거나 잘못된 값일 수 있다.
  오래 멈췄다가 다시 거래된 종목과 처음 거래된 종목은 세지 않는다.
"""

from collections import defaultdict
from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from frontier_analytics.instruments.models import Instrument
from frontier_analytics.storage.adjustments import PriceAdjustment
from frontier_analytics.storage.market_data import DailyBarRecord

# 점검할 최근 거래일 수와, 종목 수를 비교할 앞선 거래일 수
CHECK_DAYS = 5
BASE_DAYS = 10
COUNT_DROP = 0.03
BIG_MOVE = Decimal("0.31")
MAX_EXAMPLES = 5


def check_market(session: Session, source: str) -> dict[str, Any]:
    bar = DailyBarRecord
    days = sorted(session.scalars(select(bar.trade_date).where(bar.source == source, bar.adjusted.is_(False)).distinct()
                                  .order_by(bar.trade_date.desc()).limit(CHECK_DAYS + BASE_DAYS)))
    if not days:
        return {"source": source, "last_trade_date": None, "days_checked": 0, "issues": []}
    checked = days[-CHECK_DAYS:]
    rows = session.execute(
        select(bar.instrument_id, bar.trade_date, bar.open, bar.high, bar.low, bar.close, Instrument.exchange, Instrument.asset_type)
        .join(Instrument, Instrument.instrument_id == bar.instrument_id)
        .where(bar.source == source, bar.adjusted.is_(False), bar.trade_date >= days[0])
        .order_by(bar.instrument_id, bar.trade_date)).all()
    ratios = {(i, d): r for i, d, r in session.execute(select(
        PriceAdjustment.instrument_id, PriceAdjustment.ex_date, PriceAdjustment.ratio).where(
            PriceAdjustment.source == source, PriceAdjustment.ex_date >= days[0]))}
    position = {d: n for n, d in enumerate(days)}
    counts: dict[date, int] = defaultdict(int)
    bad: dict[date, list[str]] = defaultdict(list)
    moves: dict[date, list[str]] = defaultdict(list)
    previous: tuple[str, date, Decimal] | None = None
    for instrument_id, day, opened, high, low, close, exchange, asset_type in rows:
        counts[day] += 1
        if not low <= opened <= high or not low <= close <= high:
            bad[day].append(instrument_id)
        elif (previous and previous[0] == instrument_id and position[day] - position[previous[1]] == 1
              and exchange in ("XKRX", "XKOS") and asset_type == "stock"):
            # 기준일에 조정이 있었으면 전날 종가를 새 단위로 바꿔 비교한다
            base = previous[2] * ratios.get((instrument_id, day), Decimal(1))
            if base > 0 and abs(close / base - 1) > BIG_MOVE:
                moves[day].append(instrument_id)
        previous = (instrument_id, day, close)
    issues = []
    for day in checked:
        before = [counts[d] for d in days[:position[day]]][-BASE_DAYS:]
        if before and counts[day] < sum(before) / len(before) * (1 - COUNT_DROP):
            issues.append({"code": "count_drop", "trade_date": day, "count": counts[day], "examples": [],
                           "detail": f"{counts[day]} instruments, usually about {round(sum(before) / len(before))}"})
        for code, found in (("bad_prices", bad[day]), ("big_moves", moves[day])):
            if found:
                issues.append({"code": code, "trade_date": day, "count": len(found), "examples": found[:MAX_EXAMPLES], "detail": None})
    return {"source": source, "last_trade_date": days[-1], "days_checked": len(checked), "issues": issues}
