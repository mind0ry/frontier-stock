"""frontier-execution HTTP 클라이언트: 계좌·활성 위험 정책 조회와 주문 의도 접수. 자동 재시도하지 않는다.

계약 기준: frontier-execution/contracts/openapi-v1.json (소스 import 금지).
같은 Idempotency-Key로 다시 보내면 기존 주문의 현재 상태를 돌려받는다.
"""

import asyncio
import uuid
from typing import Any

import httpx


class ExecutionClientError(Exception):
    def __init__(self, message: str, status_code: int | None = None):
        super().__init__(message)
        self.status_code = status_code


class ExecutionClient:
    def __init__(self, base_url: str, timeout: float = 5.0, transport: httpx.AsyncBaseTransport | None = None, token: str = ""):
        headers = {"X-Caller-Service": "core"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        self._client = httpx.AsyncClient(base_url=base_url, timeout=timeout, transport=transport, headers=headers)

    async def aclose(self) -> None:
        await self._client.aclose()

    async def _call(self, method: str, path: str, request_id: str | None, **kwargs) -> Any:
        headers = {"X-Request-ID": request_id or uuid.uuid4().hex, **kwargs.pop("headers", {})}
        try:
            response = await self._client.request(method, path, headers=headers, **kwargs)
            body = response.json() if response.status_code < 400 else None
        except (httpx.HTTPError, ValueError) as exc:
            raise ExecutionClientError(f"execution request failed: {type(exc).__name__}") from exc
        if body is None:
            raise ExecutionClientError(f"execution returned {response.status_code}: {response.text[:300]}", response.status_code)
        return body

    async def account(self, account_id: str, request_id: str | None = None) -> dict[str, Any]:
        return await self._call("GET", f"/api/v1/accounts/{account_id}", request_id)

    async def active_policy(self, currency: str, request_id: str | None = None) -> dict[str, Any]:
        return await self._call("GET", "/api/v1/risk-policies/active", request_id, params={"currency": currency})

    async def overview(self, limit: int, request_id: str | None = None) -> dict[str, Any]:
        """화면용 묶음: 긴급 정지 상태, 계좌와 보유, 최근 주문."""
        switch, accounts, orders = await asyncio.gather(
            self._call("GET", "/api/v1/kill-switch", request_id),
            self._call("GET", "/api/v1/accounts", request_id),
            self._call("GET", "/api/v1/order-intents", request_id, params={"limit": limit}),
        )
        return {"kill_switch": switch, "accounts": accounts, "orders": orders}

    async def place_order(self, body: dict[str, Any], idempotency_key: str, request_id: str | None = None) -> dict[str, Any]:
        return await self._call("POST", "/api/v1/order-intents", request_id, json=body,
                                headers={"Idempotency-Key": idempotency_key})
