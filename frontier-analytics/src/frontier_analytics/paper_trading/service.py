"""모의투자 로직: 가상 계좌 생성·평가, 시장가 가상 주문 체결(최근 종가 + 슬리피지 + 비용), 멱등 처리, 거절 규칙.

실시간 시세가 아직 없으므로 "현재 시각까지 알 수 있었던 가장 최근 일봉 종가"로 체결한다. 그 종가가
STALE_DAYS보다 오래됐으면 거절한다(지연 시세를 체결가로 쓰지 않는 원칙). 실제 주문은 절대 내지 않는다.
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
from frontier_analytics.errors import Conflict, DomainError, NotFound
from frontier_analytics.evaluation.performance import Fill, trade_metrics
from frontier_analytics.instruments.service import get_instrument
from frontier_analytics.paper_trading.corporate_actions import PaperCorporateAction, apply_to_position
from frontier_analytics.paper_trading.dividends import PaperDividendPayment, apply_paper_dividends
from frontier_analytics.paper_trading.models import PaperAccount, PaperOrder, PaperPosition
from frontier_analytics.storage.market_data import DailyBarRecord

# 체결 기준 종가가 이보다 오래되면 거절 (주말·연휴 고려 여유)
STALE_DAYS = 5
# 모의투자 기본 비용 가정 (백테스트 기본값과 동일)
PAPER_COSTS = CostModel()


@dataclass(frozen=True)
class OrderRequest:
    account_id: uuid.UUID
    instrument_id: str
    side: str
    quantity: int
    client_ref: str | None = None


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
) -> PaperAccount:
    if initial_cash <= 0:
        raise DomainError("initial_cash must be positive")
    if strategy:
        from frontier_analytics.strategy_engine.base import build_strategy

        try:
            build_strategy(strategy, strategy_params or {})
        except (ValueError, TypeError) as exc:
            raise DomainError(f"invalid strategy: {exc}") from exc
        if not instrument_ids:
            raise DomainError("strategy account requires instrument_ids")
    account = PaperAccount(
        name=name, currency=currency, initial_cash=initial_cash, cash=initial_cash,
        allow_synthetic=allow_synthetic, purpose=purpose,
        strategy=strategy, strategy_params=strategy_params or {}, instrument_ids=instrument_ids or [], data_source=data_source,
    )
    session.add(account)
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
    if source is not None:
        query = query.where(DailyBarRecord.source == source)
    return session.scalar(query)


def apply_corporate_actions(
    session: Session, account: PaperAccount, synthetic_sources: tuple[str, ...], now: datetime, *, commit: bool = True,
) -> int:
    """분할과 지급 가능 배당을 반영한다. 반환: 분할 적용 건수."""
    count = 0
    for position in positions(session, account.id):
        bar = latest_price(session, position.instrument_id, now, synthetic_sources, account.allow_synthetic)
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
    for pos in positions(session, account.id):
        bar = latest_price(session, pos.instrument_id, now, synthetic_sources, account.allow_synthetic)
        price = bar.close if bar else pos.avg_price
        value = price * pos.quantity
        market_value += value
        items.append({
            "instrument_id": pos.instrument_id,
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
            "return": (equity / account.initial_cash - 1) if account.initial_cash > 0 else Decimal(0)}


def _fingerprint(req: OrderRequest) -> str:
    payload = json.dumps({**req.__dict__, "account_id": str(req.account_id)}, sort_keys=True)
    return hashlib.sha256(payload.encode()).hexdigest()


def place_order(
    session: Session,
    req: OrderRequest,
    costs: CostModel,
    synthetic_sources: tuple[str, ...],
    idempotency_key: str | None = None,
    now: datetime | None = None,
) -> tuple[PaperOrder, bool]:
    """반환: (주문 기록, 새로 처리 여부). 같은 Idempotency-Key + 같은 요청이면 기존 기록을 돌려준다."""
    fingerprint = _fingerprint(req)
    if idempotency_key:
        existing = session.scalar(select(PaperOrder).where(PaperOrder.idempotency_key == idempotency_key))
        if existing is not None:
            if existing.request_hash != fingerprint:
                raise Conflict("Idempotency-Key was used with a different request")
            return existing, False
    if req.side not in ("buy", "sell") or req.quantity <= 0:
        raise DomainError("side must be buy/sell and quantity positive")

    now = now or datetime.now(timezone.utc)
    account = session.get(PaperAccount, req.account_id, with_for_update=True)
    if account is None:
        raise NotFound(f"paper account {req.account_id} not found")
    instrument = get_instrument(session, req.instrument_id)
    order = PaperOrder(
        id=uuid.uuid4(), account_id=account.id, instrument_id=req.instrument_id, side=req.side,
        quantity=req.quantity, status="rejected", fee=Decimal(0), tax=Decimal(0),
        idempotency_key=idempotency_key, request_hash=fingerprint, client_ref=req.client_ref, created_at=now,
    )

    def reject(reason: str) -> tuple[PaperOrder, bool]:
        order.reject_reason = reason
        session.add(order)
        session.commit()
        return order, True

    if instrument.currency != account.currency:
        return reject(f"currency mismatch: account {account.currency}, instrument {instrument.currency}")
    bar = latest_price(session, req.instrument_id, now, synthetic_sources, account.allow_synthetic)
    if bar is None:
        return reject("no available price")
    if now - bar.available_at > timedelta(days=STALE_DAYS):
        return reject(f"stale price: {bar.trade_date}")

    apply_corporate_actions(session, account, synthetic_sources, now, commit=False)
    slip = CostModel.rate(costs.slippage_bps)
    price = bar.close * (1 + slip) if req.side == "buy" else bar.close * (1 - slip)
    gross = price * req.quantity
    fee = gross * CostModel.rate(costs.commission_bps)
    tax = gross * CostModel.rate(costs.sell_tax_bps) if req.side == "sell" else Decimal(0)
    position = session.get(PaperPosition, (account.id, req.instrument_id), with_for_update=True)

    if req.side == "buy":
        if gross + fee > account.cash:
            return reject(f"insufficient cash: need {gross + fee:.2f}, have {account.cash:.2f}")
        account.cash -= gross + fee
        if position is None:
            position = PaperPosition(
                account_id=account.id, instrument_id=req.instrument_id, quantity=0, avg_price=Decimal(0)
            )
            session.add(position)
        # 평균단가에는 수수료를 포함한다 (실현손익 계산 일관성)
        position.avg_price = (position.avg_price * position.quantity + gross + fee) / (position.quantity + req.quantity)
        position.quantity += req.quantity
    else:
        if position is None or position.quantity < req.quantity:
            return reject("insufficient position (short selling is not allowed)")
        account.cash += gross - fee - tax
        position.quantity -= req.quantity

    order.status, order.fill_price, order.fee, order.tax = "filled", price, fee, tax
    order.price_date, order.price_source = bar.trade_date, bar.source
    session.add(order)
    session.commit()
    return order, True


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
        .where(PaperOrder.account_id == account_id, PaperOrder.status == "filled")
        .order_by(PaperOrder.created_at)
    )
    fills = [(o.created_at, Fill(o.instrument_id, o.side, o.quantity, o.fill_price, o.fee, o.tax)) for o in rows]
    fills += [
        (a.applied_at, Fill(a.instrument_id, "split", a.quantity_delta, a.cash_in_lieu))
        for a in session.scalars(select(PaperCorporateAction).where(PaperCorporateAction.account_id == account_id))
    ]
    # 같은 시각이면(주문 직전에 적용한 조정) 조정을 먼저 반영한다
    fills.sort(key=lambda item: (item[0], item[1].side != "split"))
    metrics = trade_metrics(fill for _, fill in fills)
    dividends = session.scalar(select(func.sum(PaperDividendPayment.amount)).where(PaperDividendPayment.account_id == account_id))
    if dividends is not None:
        metrics["cash_dividends"] = format(dividends.normalize(), "f")
    return metrics


def list_accounts(session: Session) -> list[PaperAccount]:
    return list(session.scalars(select(PaperAccount).order_by(PaperAccount.created_at)))
