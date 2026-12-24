"""모의투자 로직: 가상 계좌 생성·평가, 시장가 가상 주문 체결(일봉 가격 + 슬리피지 + 비용), 멱등 처리, 거절 규칙.

체결 시점은 두 가지다. next_open(AI 판단·전략 계좌)은 주문을 대기시켰다가 접수 뒤 처음 열리는 장의 시가로 체결한다. 판단에 쓴 종가로
되돌아가 체결하지 않으므로 AI 응답·검토에 걸린 시간이 가격에 반영된다. last_close(수동 주문)는 최근 일봉 종가로 바로 체결한다.
대기 주문은 다음 일봉이 수집된 뒤 계좌를 다룰 때(전략 실행·평가액 기록·주문·같은 키 재요청) 체결된다. 기준 종가가
STALE_DAYS보다 오래됐으면 거절한다(지연 시세를 체결가로 쓰지 않는 원칙).
그 일봉 거래량의 일정 비율까지만 체결하고 나머지는 취소한다. 실제 주문은 절대 내지 않는다.
거절된 주문도 기록으로 남긴다.
"""

import hashlib
import json
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from frontier_analytics.backtest.engine import CostModel
from frontier_analytics.backtest.ticks import slippage
from frontier_analytics.errors import Conflict, DomainError, NotFound
from frontier_analytics.evaluation.performance import Fill, trade_metrics
from frontier_analytics.instruments.calendar import next_open_day
from frontier_analytics.instruments.models import Instrument
from frontier_analytics.instruments.service import get_instrument, instrument_names
from frontier_analytics.paper_trading.corporate_actions import PaperCorporateAction, apply_to_position
from frontier_analytics.paper_trading.dividends import PaperDividendPayment, apply_paper_dividends
from frontier_analytics.paper_trading.models import PaperAccount, PaperOrder, PaperPosition
from frontier_analytics.storage.adjustments import load as load_adjustments
from frontier_analytics.storage.market_data import CSV_SOURCE_PREFIX, DEFAULT_PRICE_SOURCE, DailyBarRecord

# 체결 기준 종가가 이보다 오래되면 거절 (주말·연휴 고려 여유)
STALE_DAYS = 5
# 대기 주문 뒤 이 기간 안에 일봉이 없으면 거절 (긴 연휴 고려)
PENDING_DAYS = 14
# 모의투자 기본 비용 가정 (백테스트 기본값과 동일)
PAPER_COSTS = CostModel()


@dataclass(frozen=True)
class OrderRequest:
    account_id: uuid.UUID
    instrument_id: str
    side: str
    quantity: int
    client_ref: str | None = None
    fill_timing: str = "last_close"
    # 과거 재생 계좌의 주문 시각 (일반 계좌에는 쓸 수 없다)
    as_of: datetime | None = None


def create_account(
    session: Session,
    name: str,
    currency: str,
    initial_cash: Decimal,
    allow_synthetic: bool,
    purpose: str | None,
    strategy: str | None = None,
    strategy_params: dict | None = None,
    instrument_ids: list[str] | None = None,
    data_source: str | None = None,
    comparison_group: str | None = None,
    replay_start: datetime | None = None,
    *,
    commit: bool = True,
) -> PaperAccount:
    if initial_cash <= 0:
        raise DomainError("initial_cash must be positive")
    if replay_start is not None and replay_start >= datetime.now(timezone.utc):
        raise DomainError("replay_start must be in the past")
    if data_source and data_source.startswith(CSV_SOURCE_PREFIX) and replay_start is None:
        raise DomainError("CSV prices are only available to replay accounts")
    if strategy == "market_pick":
        from frontier_analytics.paper_trading.market_pick import MarketPick
        from frontier_analytics.providers.data_go_kr import SOURCE as MARKET_SOURCE

        try:
            strategy_params = MarketPick(**(strategy_params or {})).params
        except (ValueError, TypeError) as exc:
            raise DomainError(f"invalid strategy: {exc}") from exc
        if currency != "KRW":
            raise DomainError("market_pick requires a KRW account")
        if instrument_ids:
            raise DomainError("market_pick chooses instruments itself: leave instrument_ids empty")
        data_source = data_source or MARKET_SOURCE
    elif strategy == "mix":
        from frontier_analytics.paper_trading.allocation import Mix
        from frontier_analytics.providers.data_go_kr import SOURCE as MARKET_SOURCE

        try:
            strategy_params = Mix(**(strategy_params or {})).params
        except (ValueError, TypeError, ArithmeticError) as exc:
            raise DomainError(f"invalid strategy: {exc}") from exc
        if currency != "KRW":
            raise DomainError("mix requires a KRW account")
        if instrument_ids:
            raise DomainError("mix chooses instruments itself: leave instrument_ids empty")
        data_source = data_source or MARKET_SOURCE
    elif strategy == "day_trade":
        from frontier_analytics.paper_trading.day_trade import DayTrade
        from frontier_analytics.providers.data_go_kr import SOURCE as MARKET_SOURCE

        try:
            strategy_params = DayTrade(**(strategy_params or {})).params
        except (ValueError, TypeError, ArithmeticError) as exc:
            raise DomainError(f"invalid strategy: {exc}") from exc
        if currency != "KRW":
            raise DomainError("day_trade requires a KRW account")
        if instrument_ids:
            raise DomainError("day_trade chooses instruments itself: leave instrument_ids empty")
        # 일봉 출처는 그날 볼 종목을 고르는 데 쓴다. 매매는 strategy_params.minute_source의 1분봉으로 한다
        data_source = data_source or MARKET_SOURCE
    elif strategy:
        from frontier_analytics.news_intelligence.strategy_data import require_disclosure_market
        from frontier_analytics.strategy_engine.base import CapitalRaisePause, build_strategy

        try:
            rules = build_strategy(strategy, strategy_params or {})
        except (ValueError, TypeError) as exc:
            raise DomainError(f"invalid strategy: {exc}") from exc
        if not instrument_ids:
            raise DomainError("strategy account requires instrument_ids")
        if isinstance(rules, CapitalRaisePause):
            if currency != "KRW":
                raise DomainError("capital_raise_pause requires a KRW account")
            for instrument_id in instrument_ids:
                require_disclosure_market(get_instrument(session, instrument_id))
    account = PaperAccount(
        name=name, currency=currency, initial_cash=initial_cash, cash=initial_cash,
        allow_synthetic=allow_synthetic, purpose=purpose,
        strategy=strategy, strategy_params=strategy_params or {}, instrument_ids=instrument_ids or [], data_source=data_source,
        comparison_group=comparison_group, replay_clock=replay_start,
    )
    session.add(account)
    if not commit:
        return account
    try:
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        raise Conflict(f"account name {name} already exists") from exc
    session.refresh(account)
    return account


def get_account(session: Session, account_id: uuid.UUID) -> PaperAccount:
    account = session.get(PaperAccount, account_id)
    if account is None:
        raise NotFound(f"paper account {account_id} not found")
    return account


def latest_price(
    session: Session, instrument_id: str, now: datetime, synthetic_sources: tuple[str, ...], allow_synthetic: bool,
    source: str | None = None,
) -> DailyBarRecord | None:
    query = (
        select(DailyBarRecord)
        .where(
            DailyBarRecord.instrument_id == instrument_id,
            DailyBarRecord.adjusted.is_(False),
            DailyBarRecord.available_at <= now,
        )
        .order_by(DailyBarRecord.trade_date.desc())
        .limit(1)
    )
    if not allow_synthetic:
        query = query.where(DailyBarRecord.source.not_in(synthetic_sources))
    query = query.where(DEFAULT_PRICE_SOURCE if source is None else DailyBarRecord.source == source)
    return session.scalar(query)


def apply_corporate_actions(
    session: Session, account: PaperAccount, synthetic_sources: tuple[str, ...], now: datetime, *, commit: bool = True,
) -> int:
    """대기 주문을 체결하고 분할과 지급 가능 배당을 반영한다. 반환: 분할 적용 건수."""
    # 이후 분할이 먼저 적용되면 수량 기준이 어긋나므로 대기 주문을 가장 먼저 처리한다
    settle_pending(session, account, now)
    count = 0
    for position in positions(session, account.id):
        bar = latest_price(session, position.instrument_id, now, synthetic_sources, account.allow_synthetic, account.data_source)
        if bar is not None:
            count += apply_to_position(session, account, position.instrument_id, bar)
    apply_paper_dividends(session, account, synthetic_sources, now)
    if commit:
        session.commit()
    return count


def positions(session: Session, account_id: uuid.UUID) -> list[PaperPosition]:
    return list(
        session.scalars(
            select(PaperPosition)
            .where(PaperPosition.account_id == account_id, PaperPosition.quantity > 0)
            .order_by(PaperPosition.instrument_id)
        )
    )


def valuation(
    session: Session, account: PaperAccount, synthetic_sources: tuple[str, ...], now: datetime | None = None,
) -> dict:
    """계좌 평가: 현금 + 보유 종목 × 최근 종가. 가격이 없으면 평균단가로 평가하고 표시한다."""
    now = now or datetime.now(timezone.utc)
    items, market_value = [], Decimal(0)
    held = positions(session, account.id)
    names = instrument_names(session, (p.instrument_id for p in held))
    for pos in held:
        bar = latest_price(session, pos.instrument_id, now, synthetic_sources, account.allow_synthetic, account.data_source)
        price = bar.close if bar else pos.avg_price
        value = price * pos.quantity
        market_value += value
        items.append({
            "instrument_id": pos.instrument_id,
            "name": names.get(pos.instrument_id),
            "quantity": pos.quantity,
            "avg_price": pos.avg_price,
            "last_price": price,
            "price_date": bar.trade_date if bar else None,
            "price_source": bar.source if bar else None,
            "market_value": value,
            "unrealized_pnl": (price - pos.avg_price) * pos.quantity,
        })
    equity = account.cash + market_value
    return {"positions": items, "market_value": market_value, "equity": equity,
            "return": (equity * account.flow_factor / account.initial_cash - 1) if account.initial_cash > 0 else Decimal(0)}


def _fingerprint(req: OrderRequest) -> str:
    body = {**req.__dict__, "account_id": str(req.account_id)}
    if req.fill_timing == "last_close":
        # 이 필드가 생기기 전에 저장된 요청과 지문이 같도록 뺀다
        del body["fill_timing"]
    if req.as_of is None:
        del body["as_of"]
    else:
        body["as_of"] = req.as_of.astimezone(timezone.utc).isoformat()
    payload = json.dumps(body, sort_keys=True)
    return hashlib.sha256(payload.encode()).hexdigest()


def order_slippage(session: Session, instrument_id: str, price: Decimal, costs: CostModel) -> Decimal:
    """체결 손실 비율. 국내 주식은 호가 한 칸보다 작게 보지 않는다."""
    instrument = session.get(Instrument, instrument_id)
    korean = instrument is not None and instrument.exchange in ("XKRX", "XKOS") and instrument.asset_type == "stock"
    return slippage(price, CostModel.rate(costs.slippage_bps), korean)


def _execute(session: Session, account: PaperAccount, order: PaperOrder, bar: DailyBarRecord, base: Decimal,
             costs: CostModel) -> None:
    """bar의 거래량 한도 안에서 base 가격에 비용을 더해 체결하고 현금·보유를 바꾼다. 안 되면 거절로 끝낸다. 커밋은 호출자."""

    def reject(reason: str) -> None:
        order.status, order.reject_reason = "rejected", reason

    # 같은 일봉을 기준으로 나눠 낸 주문은 거래량 한도를 함께 쓴다
    done = session.scalar(select(func.coalesce(func.sum(PaperOrder.filled_quantity), 0)).where(
        PaperOrder.account_id == account.id, PaperOrder.instrument_id == order.instrument_id,
        PaperOrder.price_date == bar.trade_date, PaperOrder.price_source == bar.source))
    quantity = max(0, min(order.quantity, costs.fillable(order.quantity + int(done), bar.volume) - int(done)))
    if quantity == 0 or base <= 0:
        return reject(f"no liquidity: volume {bar.volume} on {bar.trade_date}, already filled {done}")
    slip = order_slippage(session, order.instrument_id, base, costs)
    fee_rate = CostModel.rate(costs.commission_bps)
    price = base * (1 + slip) if order.side == "buy" else base * (1 - slip)
    position = session.get(PaperPosition, (account.id, order.instrument_id), with_for_update=True)

    if order.side == "buy":
        # 출금 예정 금액은 매수에 쓰지 않는다
        spendable = max(account.cash - (account.reserved_cash or 0), Decimal(0))
        if order.fill_timing == "next_open":
            # 시가를 모르고 낸 주문이므로 가격이 올랐으면 현금으로 살 수 있는 만큼만 산다
            quantity = min(quantity, max(0, int(spendable / (price * (1 + fee_rate)))))
        gross = price * (quantity or order.quantity)
        fee, tax = gross * fee_rate, Decimal(0)
        if quantity == 0 or gross + fee > spendable:
            held_back = f" ({account.reserved_cash:.2f} reserved for withdrawal)" if account.reserved_cash > 0 else ""
            return reject(f"insufficient cash: need {gross + fee:.2f}, have {spendable:.2f}{held_back}")
        account.cash -= gross + fee
        if position is None:
            position = PaperPosition(
                account_id=account.id, instrument_id=order.instrument_id, quantity=0, avg_price=Decimal(0)
            )
            session.add(position)
        # 평균단가에는 수수료를 포함한다 (실현손익 계산 일관성)
        position.avg_price = (position.avg_price * position.quantity + gross + fee) / (position.quantity + quantity)
        position.quantity += quantity
    else:
        if position is None or position.quantity < order.quantity:
            return reject("insufficient position (short selling is not allowed)")
        gross = price * quantity
        fee, tax = gross * fee_rate, gross * CostModel.rate(costs.sell_tax_bps)
        account.cash += gross - fee - tax
        position.quantity -= quantity

    order.status = "filled" if quantity == order.quantity else "partially_filled"
    order.filled_quantity, order.fill_price, order.fee, order.tax = quantity, price, fee, tax
    order.price_date, order.price_source = bar.trade_date, bar.source


def pending_orders(session: Session, account_id: uuid.UUID) -> list[PaperOrder]:
    return list(session.scalars(select(PaperOrder).where(PaperOrder.account_id == account_id, PaperOrder.status == "pending")
                                .order_by(PaperOrder.created_at).execution_options(populate_existing=True)))


def settle_pending(session: Session, account: PaperAccount, now: datetime, costs: CostModel = PAPER_COSTS) -> int:
    """접수 뒤 처음 열린 장의 일봉이 수집된 대기 주문을 그 시가로 체결한다. 반환: 끝난 주문 수. 커밋은 호출자."""
    if not pending_orders(session, account.id):
        return 0
    # 동시에 체결하지 않도록 계좌를 잠근 뒤 다시 읽는다
    session.get(PaperAccount, account.id, with_for_update=True, populate_existing=True)
    ready, settled = [], 0
    for order in pending_orders(session, account.id):
        bar = session.scalar(
            select(DailyBarRecord)
            .where(DailyBarRecord.instrument_id == order.instrument_id, DailyBarRecord.adjusted.is_(False),
                   DailyBarRecord.source == order.price_source, DailyBarRecord.available_at <= now,
                   DailyBarRecord.trade_date >= next_open_day(account.currency, order.created_at))
            .order_by(DailyBarRecord.trade_date).limit(1))
        if bar is not None:
            ready.append((order, bar))
        elif now - order.created_at > timedelta(days=PENDING_DAYS):
            order.status, order.reject_reason = "rejected", f"no price within {PENDING_DAYS} days after the order"
            settled += 1
    # 같은 날에는 매도를 먼저 체결해 현금을 확보한다
    for order, bar in sorted(ready, key=lambda item: (item[1].trade_date, item[0].side == "buy", item[0].created_at)):
        apply_to_position(session, account, order.instrument_id, bar)
        if any(order.reference_date < a.ex_date <= bar.trade_date
               for a in load_adjustments(session, order.instrument_id, bar.source)):
            order.status, order.reject_reason = "rejected", "corporate action between the order and the open"
        else:
            _execute(session, account, order, bar, bar.open, costs)
        settled += 1
        session.flush()
    return settled


def place_order(
    session: Session,
    req: OrderRequest,
    costs: CostModel,
    synthetic_sources: tuple[str, ...],
    idempotency_key: str | None = None,
    now: datetime | None = None,
    *,
    commit: bool = True,
) -> tuple[PaperOrder, bool]:
    """반환: (주문 기록, 새로 처리 여부). 같은 Idempotency-Key + 같은 요청이면 기존 기록을 돌려준다(대기 중이면 체결을 확인한다)."""
    fingerprint = _fingerprint(req)
    virtual = now or req.as_of
    now = virtual or datetime.now(timezone.utc)
    if idempotency_key:
        existing = session.scalar(select(PaperOrder).where(PaperOrder.idempotency_key == idempotency_key))
        if existing is not None:
            if existing.request_hash != fingerprint:
                raise Conflict("Idempotency-Key was used with a different request")
            if existing.status == "pending":
                settle_pending(session, get_account(session, existing.account_id), now, costs)
                if commit:
                    session.commit()
                    session.refresh(existing)
            return existing, False
    if req.side not in ("buy", "sell") or req.quantity <= 0:
        raise DomainError("side must be buy/sell and quantity positive")

    account = session.get(PaperAccount, req.account_id, with_for_update=True)
    if account is None:
        raise NotFound(f"paper account {req.account_id} not found")
    if account.replay_clock is not None and virtual is None:
        raise DomainError("replay account requires as_of")
    if account.replay_clock is None and req.as_of is not None:
        raise DomainError("as_of is only for replay accounts")
    instrument = get_instrument(session, req.instrument_id)
    order = PaperOrder(
        id=uuid.uuid4(), account_id=account.id, instrument_id=req.instrument_id, side=req.side,
        quantity=req.quantity, filled_quantity=0, status="rejected", fee=Decimal(0), tax=Decimal(0),
        fill_timing=req.fill_timing, idempotency_key=idempotency_key, request_hash=fingerprint,
        client_ref=req.client_ref, created_at=now,
    )

    def finish(reason: str | None = None) -> tuple[PaperOrder, bool]:
        order.reject_reason = reason or order.reject_reason
        session.add(order)
        if commit:
            session.commit()
        return order, True

    if instrument.currency != account.currency:
        return finish(f"currency mismatch: account {account.currency}, instrument {instrument.currency}")
    bar = latest_price(session, req.instrument_id, now, synthetic_sources, account.allow_synthetic, account.data_source)
    if bar is None:
        return finish("no available price")
    if now - bar.available_at > timedelta(days=STALE_DAYS):
        return finish(f"stale price: {bar.trade_date}")
    order.reference_price, order.reference_date = bar.close, bar.trade_date

    apply_corporate_actions(session, account, synthetic_sources, now, commit=False)
    if req.fill_timing == "next_open":
        order.status, order.price_source = "pending", bar.source
    else:
        _execute(session, account, order, bar, bar.close, costs)
    return finish()


def list_orders(session: Session, account_id: uuid.UUID, limit: int = 100) -> list[PaperOrder]:
    get_account(session, account_id)
    return list(
        session.scalars(
            select(PaperOrder).where(PaperOrder.account_id == account_id).order_by(PaperOrder.created_at.desc()).limit(limit)
        )
    )


def performance(session: Session, account_id: uuid.UUID) -> dict:
    """체결된 주문 전체로 승률·거래당 기대수익 등을 계산한다."""
    rows = session.scalars(
        select(PaperOrder)
        .where(PaperOrder.account_id == account_id, PaperOrder.status.in_(PaperOrder.EXECUTED))
        .order_by(PaperOrder.created_at)
    )
    # 분할은 기준일 이후 가격으로 체결된 주문보다 먼저 반영한다 (apply_to_position의 대상 선정과 같은 기준)
    fills = [((o.price_date, 1, o.created_at), Fill(o.instrument_id, o.side, o.filled_quantity, o.fill_price, o.fee, o.tax)) for o in rows]
    fills += [
        ((a.ex_date, 0, a.applied_at), Fill(a.instrument_id, "split", a.quantity_delta, a.cash_in_lieu))
        for a in session.scalars(select(PaperCorporateAction).where(PaperCorporateAction.account_id == account_id))
    ]
    fills.sort(key=lambda item: item[0])
    metrics = trade_metrics(fill for _, fill in fills)
    dividends = session.scalar(select(func.sum(PaperDividendPayment.amount)).where(PaperDividendPayment.account_id == account_id))
    if dividends is not None:
        metrics["cash_dividends"] = format(dividends.normalize(), "f")
    return metrics


def list_accounts(session: Session, replay: bool = False) -> list[PaperAccount]:
    """일반 모의 계좌 또는 과거 재생 계좌 목록 (성과를 섞지 않도록 항상 나눠서 준다)."""
    clock = PaperAccount.replay_clock
    return list(session.scalars(select(PaperAccount).where(clock.is_not(None) if replay else clock.is_(None))
                                .order_by(PaperAccount.created_at)))
