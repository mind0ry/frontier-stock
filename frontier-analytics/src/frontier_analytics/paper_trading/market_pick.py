"""전 종목 규칙 계좌: 국내 전 종목에서 정해진 규칙으로 골라 한 달에 한 번 같은 비중으로 바꿔 담는다. 가상 주문만 낸다.

고르는 순서: 연구와 같은 대상(보통주,
거래대금 하한) → 거래대금 상위 LARGE_COUNT종목 → 피할 조건에 걸린 종목 제외 → 거래대금이 큰 순서로 size종목.
- 지금까지 연구에서 확인된 것은 피할 조건뿐이다. 사서 이익이 난다고 확인된 조건은 없으므로 순위는 거래하기 쉬운 순서일 뿐이다.
- avoid를 빈 목록으로 만든 계좌가 비교 기준이 된다. 두 계좌의 차이가 피할 조건의 효과다.
- 그 달 첫 일봉이 나오면 바꾼다. 그날 못 돌았으면 그 달 안에 처음 도는 날 바꾼다. 한 번의 주문은 모두 저장되거나 모두 취소된다.
- 한 자리에 배정된 돈으로 한 주도 못 사는 종목은 건너뛰고 다음 순위를 담는다. 작은 계좌는 싼 종목 쪽으로 기운다.
- prefer에 적은 조건에 걸린 종목을 먼저 담는다. 여러 조건을 적으면 더 많이 걸린 종목이 앞이고, 같으면 거래대금 순이다.
  기본은 비어 있으며, 연구에서 사는 조건이 확인됐을 때 쓴다.
- cash_in_downtrend를 켠 계좌는 교체하는 날 시장 ETF가 하락 추세(market_regime의 bear)면 새로 담지 않고 팔 수 있는 종목을 모두 판다.
  한 달에 한 번만 확인하므로 달 중간의 급락에는 반응하지 않는다. 효과는 검증 전이며 켜지 않은 계좌와 비교하려고 둔 선택 규칙이다.
- 오늘 일봉이 없는 보유 종목(거래정지 등)은 팔 수 없으므로 그대로 두고, 나머지 금액만 나눈다.
"""

from datetime import date, datetime, timedelta
from decimal import ROUND_DOWN, Decimal
from typing import Any

import numpy as np
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from frontier_analytics.backtest.engine import CostModel
from frontier_analytics.backtest.ticks import slippage
from frontier_analytics.errors import DomainError
from frontier_analytics.instruments.calendar import next_open_day
from frontier_analytics.instruments.service import instrument_names
from frontier_analytics.market_regime.rules import LOOKBACK_BARS, classify
from frontier_analytics.paper_trading import allocation, selections
from frontier_analytics.paper_trading.models import PaperAccount, PaperOrder
from frontier_analytics.paper_trading.reserve import CLIENT_REF as RESERVE_REF
from frontier_analytics.paper_trading.reserve import cancel_waiting
from frontier_analytics.paper_trading.service import (
    STALE_DAYS,
    OrderRequest,
    apply_corporate_actions,
    pending_orders,
    place_order,
    valuation,
)
from frontier_analytics.pattern_research.engine import LARGE_COUNT, SIGNALS, WARMUP, rolling_mean, price_signals, universe
from frontier_analytics.pattern_research.service import DISCLOSURES, FINANCIALS, KST, disclosure_signals, financial_signals, load_panel
from frontier_analytics.paper_trading.snapshots import MARKET_BENCHMARKS
from frontier_analytics.pattern_research.valuation import VALUATIONS, valuation_signals
from frontier_analytics.storage.adjustments import adjusted_bars
from frontier_analytics.storage.market_data import DailyBarRecord

NAME = "market_pick"
VERSION = "1"
CLIENT_REF = f"strategy:{NAME}"
# 2026-12-24 실제 자료 연구에서 이후 덜 오른다고 확인된 조건 (docs/PROGRESS.md). 거래량 급증은 오른 날과 내린 날을 모두 뺀다
DEFAULT_AVOID = ("jump_up", "jump_down", "volume_up", "volume_down", "volatile", "week_losers")
MAX_AVOID_DAYS = 20
# 화면에 보여 줄 조건 이름
LABELS = {
    "jump_up": "급등", "jump_down": "급락", "volume_up": "거래량 급증(상승)", "volume_down": "거래량 급증(하락)",
    "week_losers": "5일 수익률 하위", "week_winners": "5일 수익률 상위", "quarter_losers": "60일 수익률 하위",
    "quarter_winners": "60일 수익률 상위", "half_year_losers": "120일 수익률 하위", "half_year_winners": "120일 수익률 상위",
    "year_losers": "1년 수익률 하위", "year_winners": "1년 수익률 상위", "year_high": "1년 최고가", "year_low": "1년 최저가",
    "calm": "변동성 하위", "volatile": "변동성 상위",
    **{f"disclosure:{key}": f"{name} 공시" for key, name in DISCLOSURES.items()},
    "financial:profit_up": "영업이익 급증 발표", "financial:profit_down": "영업이익 급감 발표", "financial:turn_profit": "흑자 전환 발표",
    "financial:turn_loss": "적자 전환 발표", "financial:sales_up": "매출 급증 발표", "financial:sales_down": "매출 급감 발표",
    "valuation:book_cheap": "순자산 대비 가장 쌈", "valuation:book_expensive": "순자산 대비 가장 비쌈",
    "valuation:earnings_cheap": "이익 대비 가장 쌈", "valuation:earnings_expensive": "이익 대비 가장 비쌈",
    "valuation:loss": "최근 1년 적자", "valuation:small_cap": "시가총액 하위", "valuation:big_cap": "시가총액 상위",
}
# 250거래일 최고·최저와 MAX_AVOID_DAYS까지 계산할 수 있는 달력 일수
HISTORY = timedelta(days=430)


class MarketPick:
    """계좌에 저장하는 설정. 잘못된 값은 ValueError."""

    def __init__(self, size: int = 20, avoid: list[str] | None = None, avoid_days: int = 1, cash_in_downtrend: bool = False,
                 prefer: list[str] | None = None):
        avoid, prefer = list(DEFAULT_AVOID) if avoid is None else avoid, prefer or []
        if type(size) is not int or not 5 <= size <= 50:
            raise ValueError("size must be an integer between 5 and 50")
        if type(avoid_days) is not int or not 1 <= avoid_days <= MAX_AVOID_DAYS:
            raise ValueError(f"avoid_days must be an integer between 1 and {MAX_AVOID_DAYS}")
        allowed = {*SIGNALS, *(f"disclosure:{key}" for key in DISCLOSURES), *(f"financial:{key}" for key in FINANCIALS),
                   *(f"valuation:{key}" for key in VALUATIONS)}
        if any(not isinstance(keys, list) or any(key not in allowed for key in keys) for keys in (avoid, prefer)):
            raise ValueError(f"avoid and prefer must be lists of: {', '.join(sorted(allowed))}")
        if both := set(avoid) & set(prefer):
            raise ValueError(f"cannot avoid and prefer the same condition: {', '.join(sorted(both))}")
        # 기본값이 나중에 바뀌어도 이미 만든 계좌의 규칙은 그대로이도록 모두 저장한다
        if type(cash_in_downtrend) is not bool:
            raise ValueError("cash_in_downtrend must be true or false")
        self.size, self.avoid, self.avoid_days, self.cash_in_downtrend = size, sorted(set(avoid)), avoid_days, cash_in_downtrend
        self.prefer = sorted(set(prefer))
        self.params = {"size": size, "avoid": self.avoid, "avoid_days": avoid_days,
                       "cash_in_downtrend": cash_in_downtrend, "prefer": self.prefer}


def pick(session: Session, source: str, synthetic: bool, rules: MarketPick, now: datetime,
         synthetic_sources: tuple[str, ...] = ()) -> dict[str, Any]:
    """now까지 알 수 있었던 자료로 피할 조건을 뺀 후보(ranked, 먼저 담을 조건에 걸린 종목부터 거래대금 순).

    뺀 종목 수는 조건별로 세며 한 종목이 여러 번 세질 수 있다.
    """
    days, ids, panel = load_panel(session, source, start=now.astimezone(KST).date() - HISTORY, as_of=now,
                                  min_days=WARMUP + rules.avoid_days)
    eligible, _ = universe(panel)
    turnover = rolling_mean(np.nan_to_num(panel.close) * panel.volume, 20)[-1]
    candidates = sorted(np.flatnonzero(eligible[-1]), key=lambda n: (-turnover[n], ids[n]))[:LARGE_COUNT]

    used = {*rules.avoid, *rules.prefer}
    found = {key: value[-rules.avoid_days:].any(axis=0) for key, value in price_signals(panel, eligible).items() if key in used}
    if any(key.startswith("valuation:") for key in used):
        valued = valuation_signals(session, source, days, ids, panel, eligible, synthetic_sources, synthetic, as_of=now)
        found |= {key: value[-rules.avoid_days:].any(axis=0) for key, value in valued.items() if key in used}
    # 마지막 일봉 뒤에 나온 공시·재무 보고서도 보도록 내일 장을 하나 더 둔다
    later = [*days, now.astimezone(KST).date() + timedelta(days=1)]
    filings: dict[str, np.ndarray] = {}
    if any(key.startswith("disclosure:") for key in used):
        filings |= disclosure_signals(session, later, ids, synthetic, as_of=now)
    if any(key.startswith("financial:") for key in used):
        filings |= financial_signals(session, later, ids, synthetic_sources, synthetic, as_of=now)
    found |= {key: value[-rules.avoid_days - 1:].any(axis=0) for key, value in filings.items() if key in used}
    avoided = {key: int(hit[candidates].sum()) for key, hit in sorted(found.items()) if key in rules.avoid}
    reasons = {ids[n]: [key for key, hit in sorted(found.items()) if hit[n]] for n in candidates}
    excluded = {i: keys for i, hits in reasons.items() if (keys := [key for key in hits if key in rules.avoid])}
    preferred = {i: keys for i, hits in reasons.items() if i not in excluded and (keys := [key for key in hits if key in rules.prefer])}
    # 먼저 담을 조건에 많이 걸린 종목부터, 같으면 거래대금 순
    first = sorted(preferred, key=lambda i: -len(preferred[i]))
    return {"trade_date": days[-1], "candidates": len(candidates), "avoided": avoided,
            "ranked": [*first, *(i for i in reasons if i not in excluded and i not in preferred)], "excluded": excluded,
            "preferred": preferred}


def market_trend(session: Session, source: str, now: datetime) -> str | None:
    """시장 ETF의 추세(bull | bear | sideways). 같은 출처의 일봉이 모자라면 None."""
    rows = list(reversed(session.scalars(
        select(DailyBarRecord)
        .where(DailyBarRecord.instrument_id == MARKET_BENCHMARKS["KRW"], DailyBarRecord.source == source,
               DailyBarRecord.adjusted.is_(False), DailyBarRecord.available_at <= now)
        .order_by(DailyBarRecord.trade_date.desc()).limit(LOOKBACK_BARS)).all()))
    regimes = classify([r.close for r in adjusted_bars(session, rows)]) if rows else []
    return regimes[-1].trend if regimes and regimes[-1] is not None else None


def _last_day(session: Session, source: str, now: datetime) -> tuple[date, datetime] | None:
    row = session.execute(
        select(DailyBarRecord.trade_date, func.max(DailyBarRecord.available_at))
        .where(DailyBarRecord.source == source, DailyBarRecord.adjusted.is_(False), DailyBarRecord.available_at <= now,
               DailyBarRecord.trade_date <= now.astimezone(KST).date())
        .group_by(DailyBarRecord.trade_date).order_by(DailyBarRecord.trade_date.desc()).limit(1)).first()
    return (row[0], row[1]) if row else None


def run_market_pick(session: Session, account: PaperAccount, costs: CostModel, synthetic_sources: tuple[str, ...], now: datetime,
                    *, commit: bool = True) -> dict[str, Any]:
    # 동시에 두 번 바꾸지 않도록 계좌를 잠근다
    session.get(PaperAccount, account.id, with_for_update=True, populate_existing=True)
    rules, source = MarketPick(**allocation.rules_of(account, NAME)), account.data_source
    mixed = account.strategy == allocation.NAME
    if mixed:
        from frontier_analytics.pattern_research.issues import latest_playbook, learned_conditions

        # 피할 조건과 먼저 담을 조건은 모의매매로 배운 것을 쓴다. 아직 배우지 않았으면 계좌의 설정(기본값)이다
        learned = learned_conditions(latest_playbook(session, source, now))
        if learned is not None:
            rules = MarketPick(**{**rules.params, **learned})
    synthetic = source in synthetic_sources
    if synthetic and not account.allow_synthetic:
        raise DomainError("account does not allow synthetic prices")
    apply_corporate_actions(session, account, synthetic_sources, now, commit=False)
    outcome: dict[str, Any] = {"account_id": str(account.id), "strategy": NAME, "plans": [], "orders": [], "run_at": now.isoformat()}

    def finish(**extra: Any) -> dict[str, Any]:
        if commit:
            session.commit()
        return outcome | extra

    last = _last_day(session, source, now)
    if last is None or now - last[1] > timedelta(days=STALE_DAYS):
        return finish(skipped=f"no fresh {source} prices")
    day = last[0]
    # 주문이 하나도 없던 달(같은 종목을 그대로 두었거나 쉬는 달)도 선정 기록으로 이미 바꾼 달임을 안다
    state = account.strategy_state or {}
    chosen_on = state.get("trade_date")
    # 투자방식의 비율을 바꿨으면 그 달에 이미 골랐어도 한 번 더 맞춘다
    changed = bool(chosen_on) and state.get("revision", 0) != allocation.revision(account)
    # 나눈 계좌는 하락 추세가 되면 달을 기다리지 않고 쉬고, 상승 추세로 돌아와야 다시 담는다 (횡보에서 들락거리지 않게)
    trend = market_trend(session, source, now) if rules.cash_in_downtrend else None
    rested = mixed and bool(state.get("resting"))
    resting = trend == "bear" or (rested and trend != "bull")
    if mixed and chosen_on and resting != rested:
        changed = True
    if not changed and ((chosen_on and date.fromisoformat(chosen_on) >= day.replace(day=1)) or session.scalar(select(PaperOrder.id).where(
            PaperOrder.account_id == account.id, PaperOrder.client_ref == CLIENT_REF,
            PaperOrder.reference_date >= day.replace(day=1)).limit(1))):
        return finish(skipped="already rebalanced this month")

    # 출금용 매도가 걸려 있으면 그 종목을 바꿀 수 없다.
    # 장이 열리기 전이면 취소하고(전략이 출금액만큼 덜 담는다), 이미 열렸으면 그 장의 일봉을 기다린다.
    # 그 장의 일봉이 들어왔는데도 남아 있는 주문은 거래가 정지된 종목이므로 기다리지 않는다
    cancel_waiting(session, account, now)
    if any(o.client_ref == RESERVE_REF and next_open_day(account.currency, o.created_at) > day
           for o in pending_orders(session, account.id)):
        return finish(skipped="waiting for withdrawal sales to settle")
    if changed and any(next_open_day(account.currency, o.created_at) > day for o in pending_orders(session, account.id)):
        return finish(skipped="waiting for previous orders to settle")

    chosen = pick(session, source, synthetic, rules, now, synthetic_sources)
    value = valuation(session, account, synthetic_sources, now)
    # 단타로 들고 있는 종목은 오늘 안에 팔리므로 이 방식의 보유로 보지 않는다
    # 이슈 매매로 산 종목도 그 방식이 정한 때에 팔도록 둔다
    owners = allocation.owners(session, account.id) if mixed else {}
    others = {i for i, part in owners.items() if part in (allocation.DAY, allocation.ISSUE)} | (
        allocation.open_day_trades(session, account.id).keys())
    held = {p["instrument_id"]: p for p in value["positions"] if p["instrument_id"] not in others}
    waiting = {o.instrument_id for o in pending_orders(session, account.id)}
    # 팔 수 없는 종목의 금액은 나눌 돈에서 뺀다
    stuck = {i for i, p in held.items() if p["price_date"] != day or i in waiting}
    # 출금 예정 금액을 뺀 계좌 전체에서 이 방식의 몫을 구하고, 팔 수 없는 종목의 금액은 나눌 돈에서 뺀다
    total = max(value["equity"] - account.reserved_cash, Decimal(0))
    stuck_stocks = stuck - {allocation.INDEX_ID} if mixed else stuck
    investable = max(total * allocation.share(account, NAME) - sum((held[i]["market_value"] for i in stuck_stocks), Decimal(0)), Decimal(0))
    closes = dict(session.execute(select(DailyBarRecord.instrument_id, DailyBarRecord.close).where(
        DailyBarRecord.source == source, DailyBarRecord.adjusted.is_(False), DailyBarRecord.trade_date == day,
        DailyBarRecord.instrument_id.in_({*chosen["ranked"], *held, *([allocation.INDEX_ID] if mixed else [])}))).tuples().all())
    slots = max(rules.size - len(stuck_stocks), 0)
    if resting or investable <= 0:
        slots = 0
    # 슬리피지·수수료를 포함한 예상 매수가로 수량을 잡는다
    fee, base_slip = 1 + CostModel.rate(costs.commission_bps), CostModel.rate(costs.slippage_bps)
    prices = {i: close * (1 + slippage(close, base_slip, True)) * fee for i, close in closes.items()}
    targets = {i: 0 for i in held if i not in stuck}
    picked, unaffordable, excluded, preferred = [], 0, chosen.pop("excluded"), chosen.pop("preferred")
    for instrument_id in chosen.pop("ranked"):
        if len(picked) == slots:
            break
        if instrument_id in stuck | waiting | others or not closes.get(instrument_id):
            continue
        quantity = int((investable / slots / prices[instrument_id]).to_integral_value(ROUND_DOWN))
        if quantity < 1:
            unaffordable += 1
            continue
        picked.append(instrument_id)
        targets[instrument_id] = quantity
    index_close = closes.get(allocation.INDEX_ID) if mixed else None
    if index_close and allocation.INDEX_ID not in stuck | waiting:
        index_price = index_close * (1 + base_slip) * fee
        index_budget = Decimal(0) if resting else total * allocation.share(account, allocation.INDEX)
        targets[allocation.INDEX_ID] = int((index_budget / index_price).to_integral_value(ROUND_DOWN))

    plans = [{"instrument_id": i, "as_of_trade_date": day.isoformat(), "current": held[i]["quantity"] if i in held else 0, "target": t}
             for i, t in targets.items()]
    plans += [{"instrument_id": i, "as_of_trade_date": day.isoformat(), "skipped": "cannot be sold today"} for i in sorted(stuck)]
    orders = []
    # 같은 날 비율을 바꿔 다시 맞출 때 앞선 주문과 키가 겹치지 않게 한다
    version = f":{allocation.revision(account)}" if allocation.revision(account) else ""
    # 매도 먼저, 그다음 매수
    for plan in sorted((p for p in plans if "target" in p), key=lambda p: p["target"] > p["current"]):
        if not (delta := plan["target"] - plan["current"]):
            continue
        order, _ = place_order(
            session, OrderRequest(account.id, plan["instrument_id"], "buy" if delta > 0 else "sell", abs(delta), client_ref=CLIENT_REF,
                                  fill_timing="next_open"),
            costs, synthetic_sources, idempotency_key=f"strategy:{account.id}:{day.isoformat()}:{plan['instrument_id']}{version}", now=now,
            commit=False)
        orders.append({"instrument_id": order.instrument_id, "side": order.side, "quantity": order.quantity,
                       "filled_quantity": order.filled_quantity, "status": order.status, "reject_reason": order.reject_reason,
                       "order_id": str(order.id)})
    selection = {**chosen, "trade_date": day.isoformat(), "picked": picked, "unaffordable": unaffordable}
    names = instrument_names(session, [*picked, *excluded])
    account.strategy_state = {
        **selection, "run_at": now.isoformat(), "labels": {key: LABELS[key] for key in [*rules.avoid, *rules.prefer]},
        "picked": [{"instrument_id": i, "name": names.get(i)} | ({"reasons": preferred[i]} if i in preferred else {}) for i in picked],
        "excluded": [{"instrument_id": i, "name": names.get(i), "reasons": keys} for i, keys in excluded.items()],
        "kept_unsold": sorted(stuck),
    }
    if rules.cash_in_downtrend:
        # resting이면 시장이 하락 추세라 새로 담지 않았다. market_trend가 None이면 시장 ETF 일봉이 없어 확인하지 못한 것이다
        account.strategy_state |= {"market_trend": trend, "resting": resting}
    selections.record(session, account, day, account.strategy_state, now)
    if mixed:
        # 위에서 이미 DB에 한 번 쓴 값이라 새 dict로 바꿔야 변경이 저장된다 (제자리에서 고치면 놓친다)
        kept = {part: state[part] for part in (allocation.DAY, allocation.ISSUE) if part in state}
        account.strategy_state = {**account.strategy_state, "revision": allocation.revision(account),
                                  "index_missing": allocation.share(account, allocation.INDEX) > 0 and index_close is None,
                                  "learned": learned is not None, **kept}
    return finish(plans=plans, orders=orders, selection=selection)
