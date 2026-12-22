"""CEO 승인 정책: 키별 버전 관리(초안 → CEO 활성화 → 이전 버전 retired). AI 직원은 정책을 만들거나 바꿀 수 없다(MASTER_PROMPT §9).

알려진 키는 값 형식을 검증한다. 현재 키:
- risk.paper: 모의 판단 실행 한도 {"currency": "KRW|USD", "max_order_value": "Decimal 문자열 > 0"}
실제 한도 값은 CEO가 정한다(docs/USER_ACTIONS.md U6). 활성 정책이 없으면 한도 검사를 하지 않는다.
"""

from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from frontier_core.errors import Conflict, DomainError, NotFound
from frontier_core.policies.models import Policy

CEO_ACTOR = "ceo"
RISK_PAPER = "risk.paper"


class Forbidden(DomainError):
    status_code = 403
    code = "forbidden"


def validate_value(key: str, value: dict[str, Any]) -> dict[str, Any]:
    if key == RISK_PAPER:
        if value.get("currency") not in ("KRW", "USD"):
            raise DomainError("risk.paper.currency must be KRW or USD")
        try:
            limit = Decimal(str(value.get("max_order_value")))
        except (InvalidOperation, ValueError) as exc:
            raise DomainError("risk.paper.max_order_value must be a decimal string") from exc
        if not limit.is_finite() or limit <= 0:
            raise DomainError("risk.paper.max_order_value must be positive")
        return {**value, "max_order_value": format(limit.normalize(), "f")}
    return value


async def create_draft(session: AsyncSession, key: str, value: dict, description: str, created_by: str) -> Policy:
    if created_by != CEO_ACTOR:
        raise Forbidden("only the CEO can create a policy")
    value = validate_value(key, value)
    latest = await session.scalar(select(func.max(Policy.version)).where(Policy.key == key))
    policy = Policy(key=key, version=(latest or 0) + 1, value=value, status="draft",
                    description=description, created_by=created_by)
    session.add(policy)
    try:
        await session.commit()
    except IntegrityError as exc:
        # 동시에 같은 버전 번호를 만든 경우 (고유 제약)
        await session.rollback()
        raise Conflict(f"policy {key} was modified concurrently, retry") from exc
    await session.refresh(policy)
    return policy


async def activate(session: AsyncSession, key: str, version: int, actor: str, note: str) -> Policy:
    if actor != CEO_ACTOR:
        raise Forbidden("only the CEO can activate a policy")
    policy = await session.scalar(
        select(Policy).where(Policy.key == key, Policy.version == version).with_for_update()
    )
    if policy is None:
        raise NotFound(f"policy {key} v{version} not found")
    if policy.status != "draft":
        raise Conflict(f"policy {key} v{version} is {policy.status}")
    current = await session.scalar(select(Policy).where(Policy.key == key, Policy.status == "active").with_for_update())
    if current is not None:
        current.status = "retired"
        await session.flush()
    policy.status, policy.approved_by, policy.approval_note = "active", actor, note
    policy.approved_at = datetime.now(timezone.utc)
    try:
        await session.commit()
    except IntegrityError as exc:
        # 동시에 다른 버전이 활성화된 경우 (활성 1개 부분 고유 인덱스)
        await session.rollback()
        raise Conflict(f"another version of {key} was activated concurrently") from exc
    await session.refresh(policy)
    return policy


async def get_active(session: AsyncSession, key: str) -> Policy | None:
    return await session.scalar(select(Policy).where(Policy.key == key, Policy.status == "active"))


async def list_policies(session: AsyncSession, key: str | None = None) -> list[Policy]:
    query = select(Policy).order_by(Policy.key, Policy.version.desc())
    if key:
        query = query.where(Policy.key == key)
    return list(await session.scalars(query))


def check_paper_order(policy: Policy | None, quantity: int, price: Decimal | None, currency: str | None) -> str | None:
    """모의 주문 한도 검사. 반환: 위반 사유(없으면 None). 정책이 없으면 검사하지 않는다."""
    if policy is None:
        return None
    if price is None or currency is None:
        return "risk policy active but market price/currency unknown (context snapshot unavailable)"
    if currency != policy.value["currency"]:
        return f"risk policy currency {policy.value['currency']} != instrument currency {currency}"
    value = price * quantity
    limit = Decimal(policy.value["max_order_value"])
    if value > limit:
        return f"order value {value} exceeds risk.paper max_order_value {limit}"
    return None
