"""frontier-analytics HTTP 클라이언트: 시점 기준 Market Context 조회, 모의(paper) 주문, 화면용 목록 조회.
연결 오류만 제한 재시도, 요청 ID 전파.

계약 기준: frontier-analytics/contracts/openapi-v1.json (소스 import 금지). 실제 주문 API는 존재하지 않으며 호출하지 않는다.
모의 주문은 Idempotency-Key를 반드시 보내 재시도해도 한 번만 체결되게 한다.
"""

import uuid
from datetime import date
from typing import Any

import httpx
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

_RETRYABLE = (httpx.ConnectError, httpx.ConnectTimeout, httpx.ReadTimeout)


class AnalyticsClientError(Exception):
    def __init__(self, message: str, status_code: int | None = None):
        super().__init__(message)
        self.status_code = status_code


class AnalyticsClient:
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

    async def reserve(self, account_id: str, amount: str, note: str | None, request_id: str | None = None) -> dict[str, Any]:
        """모의 계좌의 출금 예정 금액을 정한다(0이면 해제). 반환: 계좌와 현금을 마련하려고 낸 가상 매도 주문."""
        return await self._call("PUT", f"/api/v1/paper/accounts/{account_id}/reserve", request_id, json={"amount": amount, "note": note})

    async def withdraw(self, account_id: str, amount: str | None, note: str | None, key: str | None,
                       request_id: str | None = None) -> dict[str, Any]:
        """CEO가 실제로 출금한 금액을 모의 계좌의 현금에서 뺀다. amount가 없으면 출금 예정 금액 전부."""
        return await self._call("POST", f"/api/v1/paper/accounts/{account_id}/withdrawals", request_id,
                                json={"amount": amount, "note": note}, headers={"Idempotency-Key": key} if key else {})

    async def deposit(self, account_id: str, amount: str, note: str | None, key: str | None,
                      request_id: str | None = None) -> dict[str, Any]:
        """CEO가 더 넣은 돈을 모의 계좌의 현금에 더한다."""
        return await self._call("POST", f"/api/v1/paper/accounts/{account_id}/deposits", request_id,
                                json={"amount": amount, "note": note}, headers={"Idempotency-Key": key} if key else {})

    async def send(self, method: str, path: str, body: dict[str, Any], request_id: str | None = None, key: str | None = None) -> Any:
        """바꾸는 요청. 화면의 제어 API가 정해 둔 경로와 입력으로만 부른다."""
        return await self._call(method, path, request_id, json=body, headers={"Idempotency-Key": key} if key else {})

    async def is_ready(self) -> bool:
        """서비스와 그 DB가 정상인지. 화면 표시용이라 재시도하지 않는다."""
        try:
            return (await self._client.get("/ready", timeout=3)).status_code == 200
        except httpx.HTTPError:
            return False

    async def get(self, path: str, request_id: str | None = None, params: dict[str, Any] | None = None) -> Any:
        return await self._call("GET", path, request_id, params=params or {})

    async def market_context(
        self, instrument_id: str, as_of: str | None = None, include_synthetic: bool = False,
        request_id: str | None = None, data_source: str | None = None,
    ) -> dict[str, Any]:
        """data_source를 주면 그 출처의 일봉만 쓴다."""
        params: dict[str, Any] = {"include_synthetic": str(include_synthetic).lower()}
        if as_of:
            params["as_of"] = as_of
        if data_source:
            params["data_source"] = data_source
        return await self._call("GET", f"/api/v1/instruments/{instrument_id}/context", request_id, params=params)

    async def mentions(self, text: str, limit: int, request_id: str | None = None) -> list[str]:
        """문장에 이름·코드·별칭으로 나온 종목의 ID."""
        rows = await self._call("POST", "/api/v1/instruments/mentions", request_id, json={"text": text[:20000], "limit": limit})
        return [r["instrument_id"] for r in rows]

    async def is_session(self, calendar: str, day: date) -> bool:
        """거래소 현지 날짜가 거래일인지."""
        return (await self.get(f"/api/v1/market-calendar/{calendar}/{day.isoformat()}"))["is_session"]

    async def macro(
        self, as_of: str | None = None, include_synthetic: bool = False, request_id: str | None = None
    ) -> list[dict[str, Any]]:
        params = {"include_synthetic": str(include_synthetic).lower(), **({"as_of": as_of} if as_of else {})}
        return await self.get("/api/v1/macro", request_id, params)

    async def market_regime(
        self, as_of: str | None = None, include_synthetic: bool = False, request_id: str | None = None
    ) -> list[dict[str, Any]]:
        params = {"include_synthetic": str(include_synthetic).lower(), **({"as_of": as_of} if as_of else {})}
        return await self.get("/api/v1/market-regime", request_id, params)

    async def screener(
        self, currency: str, limit: int, as_of: str | None = None, include_synthetic: bool = False, request_id: str | None = None
    ) -> dict[str, Any]:
        params = {"currency": currency, "limit": limit, "include_synthetic": str(include_synthetic).lower(),
                  **({"as_of": as_of} if as_of else {})}
        # 전체 종목의 일봉을 읽어 계산하므로 다른 조회보다 오래 기다린다
        return await self._call("GET", "/api/v1/screener", request_id, params=params, timeout=30)

    async def paper_account(self, account_id: str, request_id: str | None = None) -> dict[str, Any]:
        return await self._call("GET", f"/api/v1/paper/accounts/{account_id}", request_id)

    async def paper_orders(self, account_id: str, request_id: str | None = None) -> list[dict[str, Any]]:
        return await self._call("GET", f"/api/v1/paper/accounts/{account_id}/orders", request_id, params={"limit": 100})

    async def advance_replay(self, account_id: str, to: str, request_id: str | None = None) -> dict[str, Any]:
        """재생 계좌의 가상 시계를 옮기고 그 시점의 계좌 상태를 받는다. 이미 지났으면 그대로다."""
        # 이벤트 사이가 길면 그동안의 하루하루를 모두 처리하므로 오래 걸릴 수 있다
        return await self._call("POST", f"/api/v1/paper/accounts/{account_id}/advance", request_id, json={"to": to}, timeout=30)

    async def prepare_comparison(self, body: dict[str, Any], request_id: str | None = None) -> dict[str, Any]:
        """AI 포함 재생 비교의 계좌와 이벤트를 준비한다. comparison_id가 같으면 다시 불러도 한 번만 만든다."""
        return await self._call("POST", "/api/v1/replay/decision-comparisons", request_id, json=body, timeout=30)

    async def strategy_signal(self, account_id: str, instrument_id: str, as_of: str, request_id: str | None = None) -> dict[str, Any]:
        """전략 계좌의 규칙이 as_of에 내는 신호."""
        return await self._call("GET", f"/api/v1/paper/accounts/{account_id}/signals/{instrument_id}", request_id, params={"as_of": as_of})

    async def news(
        self, instrument_id: str | None, as_of: str | None = None, include_synthetic: bool = False, limit: int = 50,
        request_id: str | None = None,
    ) -> list[dict[str, Any]]:
        params = {**({"instrument_id": instrument_id} if instrument_id else {}), "limit": limit,
                  "include_synthetic": str(include_synthetic).lower(),
                  **({"as_of": as_of} if as_of else {})}
        return await self._call("GET", "/api/v1/news", request_id, params=params)

    async def place_paper_order(
        self,
        account_id: str,
        instrument_id: str,
        side: str,
        quantity: int,
        idempotency_key: str,
        client_ref: str | None = None,
        request_id: str | None = None,
        as_of: str | None = None,
    ) -> dict[str, Any]:
        body = {
            "account_id": account_id,
            "instrument_id": instrument_id,
            "side": side,
            "quantity": quantity,
            "client_ref": client_ref,
            # 판단에 쓴 종가가 아니라 주문 뒤 처음 열리는 장의 시가로 체결한다
            "fill_timing": "next_open",
            # 과거 재생 판단은 재생 계좌의 가상 시각으로 주문한다
            **({"as_of": as_of} if as_of else {}),
        }
        return await self._call(
            "POST", "/api/v1/paper/orders", request_id, json=body, headers={"Idempotency-Key": idempotency_key}
        )
