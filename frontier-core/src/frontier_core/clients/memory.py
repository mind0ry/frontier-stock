"""frontier-memory HTTP 클라이언트: 기억 검색·후보 등록. 타임아웃, 연결 오류 시 제한된 재시도, 요청 ID 전파.

계약 기준: frontier-memory/contracts/openapi-v1.json (소스 import 금지, HTTP로만 통신).
"""

import uuid
from dataclasses import dataclass
from typing import Any

import httpx
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

# 연결 실패·타임아웃만 재시도한다. 4xx/5xx 응답은 재시도하지 않는다.
_RETRYABLE = (httpx.ConnectError, httpx.ConnectTimeout, httpx.ReadTimeout)


class MemoryClientError(Exception):
    pass


@dataclass(frozen=True)
class MemoryHit:
    id: str
    content: str
    namespace: str
    source: str
    observed_at: str
    score: float


class MemoryClient:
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
    async def _post(self, path: str, body: dict[str, Any], headers: dict[str, str]) -> httpx.Response:
        return await self._client.post(path, json=body, headers=headers)

    async def _call(self, path: str, body: dict[str, Any], headers: dict[str, str]) -> dict[str, Any]:
        try:
            response = await self._post(path, body, headers)
        except httpx.HTTPError as exc:
            raise MemoryClientError(f"memory request failed: {exc!r}") from exc
        if response.status_code >= 400:
            raise MemoryClientError(f"memory returned {response.status_code}: {response.text[:200]}")
        return response.json()

    async def search(
        self,
        query: str,
        namespaces: list[str],
        limit: int = 5,
        as_of: str | None = None,
        modes: list[str] | None = None,
        request_id: str | None = None,
    ) -> list[MemoryHit]:
        body: dict[str, Any] = {"query": query, "namespaces": namespaces, "limit": limit}
        if as_of:
            body["as_of"] = as_of
        if modes:
            body["modes"] = modes
        data = await self._call("/api/v1/memories/search", body, {"X-Request-ID": request_id or uuid.uuid4().hex})
        return [
            MemoryHit(
                id=h["memory"]["id"],
                content=h["memory"]["content"],
                namespace=h["memory"]["namespace"],
                source=h["memory"]["source"],
                observed_at=h["memory"]["observed_at"],
                score=h["score"],
            )
            for h in data["hits"]
        ]

    async def propose(
        self,
        namespace: str,
        kind: str,
        content: str,
        mode: str,
        source: str,
        observed_at: str,
        idempotency_key: str,
        source_ref: str | None = None,
        metadata: dict[str, Any] | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        """기억 후보 등록. 검증(verified 승격)은 별도 절차로만 한다."""
        body = {
            "namespace": namespace,
            "kind": kind,
            "content": content,
            "mode": mode,
            "source": source,
            "observed_at": observed_at,
            "source_ref": source_ref,
            "metadata": metadata or {},
        }
        headers = {"Idempotency-Key": idempotency_key, "X-Request-ID": request_id or uuid.uuid4().hex}
        return await self._call("/api/v1/memories/candidates", body, headers)


def employee_namespaces(employee_id: str) -> list[str]:
    """직원이 검색할 namespace: 개인 기억 + 회사 공용 지식."""
    return [f"employee:{employee_id}", "shared"]
