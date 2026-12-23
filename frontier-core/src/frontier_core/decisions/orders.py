"""판단을 frontier-execution 주문으로 실행한다: 승인 시 위험 정책 버전 고정, 주문 의도 전송, 결과 반영.

최종 결과는 execution의 order_finished 이벤트로 온다. 이벤트가 늦거나 유실되면 execute를 다시 호출해 같은 키로 현재 상태를 받는다.
"""

import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from frontier_core.clients.execution import ExecutionClient, ExecutionClientError
from frontier_core.decisions.models import Decision
from frontier_core.decisions.schemas import ORDER_ACTIONS
from frontier_core.errors import Conflict, UpstreamError

REF_PREFIX = "decision:"
# execution이 요청 자체를 받아들이지 않은 응답. 그 밖의 오류는 주문이 접수됐을 수 있어 결과를 단정하지 않는다
_REFUSED = {404, 409, 422}
_FINAL = {"filled", "cancelled", "rejected", "broker_rejected", "not_at_broker", "shadowed"}


def _require(client: ExecutionClient | None) -> ExecutionClient:
    if client is None:
        raise UpstreamError("execution is not configured")
    return client


async def terms_for_approval(decision: Decision, client: ExecutionClient | None, trace_id: str | None) -> dict[str, Any]:
    """검토자가 승인할 때 유효한 위험 정책. 실행 전에 정책이 바뀌면 execution이 주문을 거절한다."""
    client = _require(client)
    try:
        account = await client.account(decision.execution_account_id, trace_id)
        policy = await client.active_policy(account["currency"], trace_id)
    except ExecutionClientError as exc:
        if exc.status_code == 404:
            raise Conflict("execution account not found or no approved risk policy for its currency") from exc
        raise UpstreamError(str(exc)) from exc
    return {"account_mode": account["mode"], "policy_version": policy["version"]}


def apply_order(decision: Decision, order: dict[str, Any], order_id: str) -> None:
    """주문 상태를 판단에 반영한다. order는 주문 의도 응답 또는 order_finished 이벤트의 payload."""
    status, filled = order["status"], order["filled_quantity"]
    decision.execution = {
        **decision.execution,
        "order_id": order_id, "order_status": status, "filled_quantity": filled, "fill_price": order["avg_fill_price"],
        "reject_reason": order["error"] or "; ".join(v["message"] for v in order["violations"]) or None,
    }
    if status not in _FINAL:
        decision.status = "submitted"
    elif status == "shadowed":
        decision.status = "shadowed"
    else:
        # 일부만 체결된 뒤 취소돼도 보유가 바뀌었으므로 실행된 것으로 본다. 체결 수량은 execution에 남는다
        decision.status = "executed" if filled else "execution_failed"


async def submit(session: AsyncSession, decision: Decision, client: ExecutionClient | None, trace_id: str | None) -> None:
    """decision은 잠겨 있어야 한다. 커밋은 호출자가 한다."""
    client = _require(client)
    key = f"{REF_PREFIX}{decision.id}"
    try:
        order = await client.place_order({
            "account_id": decision.execution_account_id, "instrument_id": decision.instrument_id,
            "side": ORDER_ACTIONS[decision.action], "quantity": decision.quantity,
            "policy_version": decision.execution["policy_version"],
            "strategy_version": f"core-decision:{decision.employee_id}", "client_ref": key,
        }, key, trace_id)
    except ExecutionClientError as exc:
        if exc.status_code not in _REFUSED:
            raise UpstreamError(f"{exc}; retry execute to check the order") from exc
        decision.status = "execution_failed"
        decision.execution = {**decision.execution, "error": str(exc)[:500], "status_code": exc.status_code}
        return
    apply_order(decision, order, order["id"])


async def apply_event(session: AsyncSession, payload: dict[str, Any]) -> str:
    """order_finished 이벤트를 판단에 반영한다. 반환: 수신함에 남길 처리 결과."""
    ref = payload["client_ref"] or ""
    try:
        decision_id = uuid.UUID(ref.removeprefix(REF_PREFIX)) if ref.startswith(REF_PREFIX) else None
    except ValueError:
        decision_id = None
    decision = await session.get(Decision, decision_id, with_for_update=True) if decision_id else None
    if decision is None or decision.mode != "execution" or decision.execution_account_id != payload["account_id"]:
        return "ignored_unknown_order"
    if decision.status not in ("approved", "submitted"):
        return "already_final"
    apply_order(decision, payload, payload["order_id"])
    return "decision_updated"
