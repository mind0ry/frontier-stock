"""한 계좌를 여러 투자방식의 몫으로 나누는 계좌(mix) 설정과, 몫별 금액·손익 계산.

몫은 이슈 매매(issue), 단타(day_trade), 전 종목 규칙(market_pick), 시장 ETF 보유(index)이고 나머지는 현금이다. 비율은 정수 %로 정한다.
- ETF와 전 종목 규칙은 한 달에 한 번 비율을 다시 맞춘다. 비율을 바꾸면(revision 증가) 달과 관계없이 다음 실행 때 맞춘다.
- 이슈 매매는 이슈가 날 때마다 자기 몫 안에서 사고, 이슈마다 정해진 방법으로 판다(issue_trade.py).
- 단타는 날마다 계좌 평가액의 자기 몫만큼, 남은 현금 안에서만 쓴다. 다른 몫이 가졌거나 주문해 둔 종목은 보지 않으므로
  한 종목이 두 몫에 동시에 들어가지 않는다. 그래서 마지막으로 산 주문의 표시(client_ref)로 어느 몫의 보유인지 알 수 있다.
"""

import uuid
from decimal import Decimal
from typing import Any

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from frontier_analytics.paper_trading.day_trade import CLIENT_REF as DAY_REF
from frontier_analytics.paper_trading.day_trade import NAME as DAY
from frontier_analytics.paper_trading.day_trade import PERCENT, DayTrade
from frontier_analytics.paper_trading.dividends import PaperDividendPayment
from frontier_analytics.paper_trading.models import PaperAccount, PaperOrder, PaperPosition

NAME = "mix"
INDEX, STOCKS, ISSUE, CASH = "index", "market_pick", "issue", "cash"
# KODEX 200 (snapshots.MARKET_BENCHMARKS의 원화 시장 ETF와 같다)
INDEX_ID = "XKRX:069500"
LABELS = {ISSUE: "이슈 매매", INDEX: "시장 ETF", STOCKS: "전 종목 규칙", DAY: "단타", CASH: "현금"}
# 시장 ETF는 쓰지 않는다 (사용자 결정 2026-12-24). 나머지 셋은 모두 모의매매로 배운다. 최적으로 확인된 비율은 아니다
DEFAULT_WEIGHTS = {ISSUE: 50, DAY: 15, STOCKS: 25, INDEX: 0}
# 단타 몫의 상한과, 비용·출금에 쓸 현금의 하한
MAX_DAY, MIN_CASH = 30, 5
# 몫이 작아지므로 전 종목 규칙의 기본 종목 수를 줄인다
STOCK_SIZE = 10


class Mix:
    """계좌에 저장하는 설정. 잘못된 값은 ValueError·TypeError."""

    def __init__(self, weights: dict[str, int] | None = None, market_pick: dict[str, Any] | None = None,
                 day_trade: dict[str, Any] | None = None, revision: int = 0, issue: dict[str, Any] | None = None):
        from frontier_analytics.paper_trading.market_pick import MarketPick

        weights = dict(DEFAULT_WEIGHTS) if weights is None else weights
        if not isinstance(weights, dict) or set(weights) - set(DEFAULT_WEIGHTS):
            raise ValueError(f"weights must only have: {', '.join(DEFAULT_WEIGHTS)}")
        self.weights = {key: weights.get(key, 0) for key in DEFAULT_WEIGHTS}
        if any(type(value) is not int or value < 0 for value in self.weights.values()):
            raise ValueError("weights must be whole percentages")
        if not 0 < sum(self.weights.values()) <= 100 - MIN_CASH:
            raise ValueError(f"weights must add up to between 1 and {100 - MIN_CASH} (at least {MIN_CASH}% stays in cash)")
        if self.weights[DAY] > MAX_DAY:
            raise ValueError(f"{DAY} must not exceed {MAX_DAY}%")
        if type(revision) is not int or revision < 0:
            raise ValueError("revision must be a whole number")
        issue = {"slots": 10, **(issue or {})}
        if set(issue) != {"slots"} or type(issue["slots"]) is not int or not 5 <= issue["slots"] <= 20:
            raise ValueError("issue takes only slots, an integer between 5 and 20")
        self.params = {"issue": issue, "weights": self.weights, "day_trade": DayTrade(**(day_trade or {})).params, "revision": revision,
                       "market_pick": MarketPick(**{"size": STOCK_SIZE, "cash_in_downtrend": True, **(market_pick or {})}).params}


def uses(account: PaperAccount, part: str) -> bool:
    """이 계좌가 part 방식으로 투자하는지 (몫이 0이어도 mix면 참: 남은 보유를 정리해야 한다)."""
    return account.strategy in (part, NAME)


def rules_of(account: PaperAccount, part: str) -> dict[str, Any]:
    params = account.strategy_params or {}
    return params[part] if account.strategy == NAME else params


def share(account: PaperAccount, part: str) -> Decimal:
    """계좌 평가액 중 이 방식의 몫(0~1). 한 방식만 쓰는 계좌는 1."""
    return Decimal(account.strategy_params["weights"][part]) / PERCENT if account.strategy == NAME else Decimal(1)


def revision(account: PaperAccount) -> int:
    return account.strategy_params["revision"] if account.strategy == NAME else 0


def part_state(account: PaperAccount, part: str) -> dict[str, Any]:
    """투자방식의 상태. mix 계좌의 strategy_state는 전 종목 규칙의 선정 기록이고, 단타와 이슈 매매는 그 안의 자기 이름에 둔다."""
    state = account.strategy_state or {}
    return dict(state.get(part) or {}) if account.strategy == NAME else dict(state)


def save_part_state(account: PaperAccount, part: str, state: dict[str, Any]) -> None:
    account.strategy_state = {**(account.strategy_state or {}), part: state} if account.strategy == NAME else state


def _part_of(instrument_id: str, client_ref: str | None) -> str:
    ref = client_ref or ""
    return DAY if ref.startswith(DAY_REF) else ISSUE if ref == f"strategy:{ISSUE}" else INDEX if instrument_id == INDEX_ID else STOCKS


def ledger(session: Session, account_id: uuid.UUID) -> tuple[dict[str, str], dict[str, Decimal]]:
    """(종목 → 마지막으로 산 투자방식, 투자방식 → 체결로 들어온 돈 - 나간 돈). 출금용 매도는 그 종목을 가진 방식의 것으로 센다."""
    owner: dict[str, str] = {}
    flow = dict.fromkeys(DEFAULT_WEIGHTS, Decimal(0))
    for o in session.execute(
            select(PaperOrder.instrument_id, PaperOrder.side, PaperOrder.client_ref, PaperOrder.fill_price, PaperOrder.filled_quantity,
                   PaperOrder.fee, PaperOrder.tax)
            .where(PaperOrder.account_id == account_id, PaperOrder.status.in_(PaperOrder.EXECUTED))
            .order_by(PaperOrder.price_date, PaperOrder.created_at, PaperOrder.side)):
        gross = o.fill_price * o.filled_quantity
        if o.side == "buy":
            owner[o.instrument_id] = _part_of(o.instrument_id, o.client_ref)
        flow[owner.get(o.instrument_id, STOCKS)] += (gross if o.side == "sell" else -gross) - o.fee - o.tax
    return owner, flow


def owners(session: Session, account_id: uuid.UUID) -> dict[str, str]:
    """지금 들고 있는 종목 → 그 종목을 산 투자방식."""
    owner, _ = ledger(session, account_id)
    held = session.scalars(select(PaperPosition.instrument_id).where(PaperPosition.account_id == account_id, PaperPosition.quantity > 0))
    return {i: owner.get(i, STOCKS) for i in held}


def open_day_trades(session: Session, account_id: uuid.UUID) -> dict[str, int]:
    """단타로 사서 아직 팔지 않은 종목과 수량."""
    left = func.sum(case((PaperOrder.side == "buy", PaperOrder.filled_quantity), else_=-PaperOrder.filled_quantity))
    return {i: int(n) for i, n in session.execute(
        select(PaperOrder.instrument_id, left)
        .where(PaperOrder.account_id == account_id, PaperOrder.client_ref.startswith(DAY_REF), PaperOrder.status.in_(PaperOrder.EXECUTED))
        .group_by(PaperOrder.instrument_id).having(left > 0))}


def breakdown(session: Session, account: PaperAccount, value: dict[str, Any]) -> list[dict[str, Any]] | None:
    """mix 계좌의 몫별 목표 비율, 지금 금액과 비율, 지금까지의 손익(수수료·세금 뺀 값, 받은 배당 포함)."""
    if account.strategy != NAME:
        return None
    owner, flow = ledger(session, account.id)
    now = dict.fromkeys(DEFAULT_WEIGHTS, Decimal(0))
    for p in value["positions"]:
        now[owner.get(p["instrument_id"], STOCKS)] += p["market_value"]
    profit = {key: now[key] + flow[key] for key in DEFAULT_WEIGHTS}
    for instrument_id, total in session.execute(
            select(PaperDividendPayment.instrument_id, func.sum(PaperDividendPayment.amount))
            .where(PaperDividendPayment.account_id == account.id).group_by(PaperDividendPayment.instrument_id)):
        # 배당은 지금(또는 마지막으로) 그 종목을 가진 방식의 것으로 센다
        profit[owner.get(instrument_id, STOCKS)] += total
    weights, equity = account.strategy_params["weights"], value["equity"]

    def row(key: str, weight: int, amount: Decimal, gain: Decimal | None) -> dict[str, Any]:
        return {"key": key, "label": LABELS[key], "weight": weight, "value": amount,
                "actual": amount / equity * PERCENT if equity > 0 else Decimal(0), "profit": gain}

    # 쓴 적 없는 ETF 몫은 보여 주지 않는다
    shown = [key for key in DEFAULT_WEIGHTS if key != INDEX or weights[key] or now[key] or profit[key]]
    return [*(row(key, weights[key], now[key], profit[key]) for key in shown),
            row(CASH, 100 - sum(weights.values()), account.cash, None)]


def set_weights(session: Session, account_id: uuid.UUID, weights: dict[str, int]) -> PaperAccount:
    """투자방식의 비율을 바꾼다. 보유는 전 종목 시세가 다음에 들어올 때, 단타 몫은 다음 거래일부터 맞춘다."""
    from frontier_analytics.errors import DomainError, NotFound

    account = session.get(PaperAccount, account_id, with_for_update=True, populate_existing=True)
    if account is None:
        raise NotFound(f"paper account {account_id} not found")
    if account.strategy != NAME:
        raise DomainError("only a mix account has weights")
    params = account.strategy_params
    try:
        changed = Mix(weights, params["market_pick"], params["day_trade"], params["revision"] + 1, params["issue"])
    except (ValueError, TypeError) as exc:
        raise DomainError(f"invalid weights: {exc}") from exc
    if changed.weights != params["weights"]:
        account.strategy_params = changed.params
    session.commit()
    session.refresh(account)
    return account
