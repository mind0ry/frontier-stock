"""frontier-analytics HTTP 클라이언트: 시점 기준 Market Context 조회, 모의(paper) 주문. 연결 오류만 제한 재시도, 요청 ID 전파.

계약 기준: frontier-analytics/contracts/openapi-v1.json (소스 import 금지). 실제 주문 API는 존재하지 않으며 호출하지 않는다.
모의 주문은 Idempotency-Key를 반드시 보내 재시도해도 한 번만 체결되게 한다.
"""

import uuid
from typing import Any

import httpx
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

_RETRYABLE = (httpx.ConnectError, httpx.ConnectTimeout, httpx.ReadTimeout)


class AnalyticsClientError(Exception):
    def __init__(self, message: str, status_code: int | None = None):
        super().__init__(message)
        self.status_code = status_code


class AnalyticsClient:
    def __init__(self, base_url: str, timeout: float = 5.0, transport: httpx.AsyncBaseTransport | None = None):
        self._client = httpx.AsyncClient(base_url=base_url, timeout=timeout, transport=transport)

    async def aclose(self) -> None:
        await self._client.aclose()

    @retry(
        retry=retry_if_exception_type(_RETRYABLE),
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=0.2, max=2),
        reraise=True,
    )
    async def _send(self, method: str, path: str, **kwargs) -> httpx.Response:
        return await self._client.request(method, path, **kwargs)

    async def _call(self, method: str, path: str, request_id: str | None, **kwargs) -> dict[str, Any]:
        headers = {"X-Request-ID": request_id or uuid.uuid4().hex, **kwargs.pop("headers", {})}
        try:
            response = await self._send(method, path, headers=headers, **kwargs)
        except httpx.HTTPError as exc:
            raise AnalyticsClientError(f"analytics request failed: {exc!r}") from exc
        if response.status_code >= 400:
            raise AnalyticsClientError(
                f"analytics returned {response.status_code}: {response.text[:300]}", response.status_code
            )
        return response.json()

    async def market_context(
        self, instrument_id: str, as_of: str | None = None, include_synthetic: bool = False,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        params: dict[str, Any] = {"include_synthetic": str(include_synthetic).lower()}
        if as_of:
            params["as_of"] = as_of
        return await self._call("GET", f"/api/v1/instruments/{instrument_id}/context", request_id, params=params)

    async def place_paper_order(
        self,
        account_id: str,
        instrument_id: str,
        side: str,
        quantity: int,
        idempotency_key: str,
        client_ref: str | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        body = {
            "account_id": account_id,
            "instrument_id": instrument_id,
            "side": side,
            "quantity": quantity,
            "client_ref": client_ref,
        }
        return await self._call(
            "POST", "/api/v1/paper/orders", request_id, json=body, headers={"Idempotency-Key": idempotency_key}
        )
