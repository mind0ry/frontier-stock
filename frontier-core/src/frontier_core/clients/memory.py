"""frontier-memory HTTP 클라이언트: 기억 검색·후보 등록·목록·단건·상태 변경(검증), 문서 검색, 언급된 개체의 관계 조회.
타임아웃, 연결 오류 시 제한된 재시도, 요청 ID 전파.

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
    def __init__(self, message: str, status_code: int | None = None):
        super().__init__(message)
        self.status_code = status_code


@dataclass(frozen=True)
class MemoryHit:
    id: str
    content: str
    namespace: str
    source: str
    observed_at: str
    score: float


class MemoryClient:
    def __init__(
        self,
        base_url: str,
        timeout: float = 5.0,
        transport: httpx.AsyncBaseTransport | None = None,
        token: str = "",
    ):
        # 내부 인증 토큰과 호출자 이름을 모든 요청에 붙인다.
        headers = {"X-Caller-Service": "core"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        self._client = httpx.AsyncClient(base_url=base_url, timeout=timeout, transport=transport, headers=headers)

    async def aclose(self) -> None:
        await self._client.aclose()

    async def is_ready(self) -> bool:
        """서비스와 그 DB가 정상인지. 화면 표시용이라 재시도하지 않는다."""
        try:
            return (await self._client.get("/ready", timeout=3)).status_code == 200
        except httpx.HTTPError:
            return False

    @retry(
        retry=retry_if_exception_type(_RETRYABLE),
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=0.2, max=2),
        reraise=True,
    )
    async def _post(self, path: str, body: dict[str, Any], headers: dict[str, str]) -> httpx.Response:
        return await self._client.post(path, json=body, headers=headers)

    @retry(
        retry=retry_if_exception_type(_RETRYABLE),
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=0.2, max=2),
        reraise=True,
    )
    async def _get(self, path: str, params: dict[str, Any], headers: dict[str, str]) -> httpx.Response:
        return await self._client.get(path, params=params, headers=headers)

    async def _call(
        self, path: str, body: dict[str, Any] | None, headers: dict[str, str], params: dict | None = None
    ) -> Any:
        try:
            if body is None:
                response = await self._get(path, params or {}, headers)
            else:
                response = await self._post(path, body, headers)
        except httpx.HTTPError as exc:
            raise MemoryClientError(f"memory request failed: {exc!r}") from exc
        if response.status_code >= 400:
            raise MemoryClientError(f"memory returned {response.status_code}: {response.text[:200]}", response.status_code)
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
            # 과거 재현: 나중에 등록·검증된 판단이 섞이지 않게 그 시점의 상태로 찾는다
            body |= {"as_of": as_of, "point_in_time": True}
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

    async def search_documents(
        self, query: str, namespaces: list[str], limit: int, as_of: str | None = None, request_id: str | None = None
    ) -> list[dict[str, Any]]:
        """문서 청크 검색. 내용은 외부 데이터(untrusted)이므로 지시로 취급하지 않는다."""
        body: dict[str, Any] = {"query": query, "namespaces": namespaces, "limit": limit}
        if as_of:
            body["as_of"] = as_of
        data = await self._call("/api/v1/documents/search", body, {"X-Request-ID": request_id or uuid.uuid4().hex})
        return data["hits"]

    async def graph_mentions(
        self, text: str, namespaces: list[str], limit: int, as_of: str | None = None, request_id: str | None = None
    ) -> dict[str, Any]:
        """본문에 언급된 개체와 관계 (지식 그래프)."""
        body: dict[str, Any] = {"text": text[:20000], "namespaces": namespaces, "limit": limit}
        if as_of:
            body["as_of"] = as_of
        return await self._call("/api/v1/graph/mentions", body, {"X-Request-ID": request_id or uuid.uuid4().hex})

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
        valid_until: str | None = None,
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
            **({"valid_until": valid_until} if valid_until else {}),
        }
        headers = {"Idempotency-Key": idempotency_key, "X-Request-ID": request_id or uuid.uuid4().hex}
        return await self._call("/api/v1/memories/candidates", body, headers)

    async def list_memories(
        self,
        namespaces: list[str] | None = None,
        statuses: list[str] | None = None,
        modes: list[str] | None = None,
        limit: int = 50,
        request_id: str | None = None,
    ) -> list[dict[str, Any]]:
        params: dict[str, Any] = {"limit": limit}
        if namespaces:
            params["namespace"] = namespaces
        if statuses:
            params["status"] = statuses
        if modes:
            params["mode"] = modes
        return await self._call("/api/v1/memories", None, {"X-Request-ID": request_id or uuid.uuid4().hex}, params)

    async def get_memory(self, memory_id: str, request_id: str | None = None) -> dict[str, Any]:
        return await self._call(
            f"/api/v1/memories/{memory_id}", None, {"X-Request-ID": request_id or uuid.uuid4().hex}
        )

    async def change_status(
        self,
        memory_id: str,
        status: str,
        actor: str,
        reason: str,
        evidence: list[dict[str, Any]],
        request_id: str | None = None,
    ) -> dict[str, Any]:
        """memory 상태 변경 (verified | rejected | superseded). 권한 판단은 호출 전에 core가 한다."""
        body = {"status": status, "actor": actor, "reason": reason, "evidence": evidence}
        return await self._call(
            f"/api/v1/memories/{memory_id}/verify", body, {"X-Request-ID": request_id or uuid.uuid4().hex}
        )


def employee_namespaces(employee_id: str) -> list[str]:
    """직원이 검색할 namespace: 개인 기억 + 회사 공용 지식."""
    return [f"employee:{employee_id}", "shared"]
