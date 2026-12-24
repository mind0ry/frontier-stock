"""Telegram 봇이 쓰는 core 조회 클라이언트. CEO 화면과 같은 API를 GET으로만 읽는다. 직원에게 보내는 요청은 desk.py에만 있다."""

from typing import Any

import httpx


class CoreUnavailable(Exception):
    """core가 응답하지 않거나 오류를 돌려줬다."""


class CoreReader:
    def __init__(self, base_url: str, token: str, timeout: float = 10.0, transport: httpx.AsyncBaseTransport | None = None):
        self.client = httpx.AsyncClient(
            base_url=base_url, timeout=timeout, transport=transport,
            headers={"Authorization": f"Bearer {token}", "X-Caller-Service": "core-telegram"},
        )

    async def aclose(self) -> None:
        await self.client.aclose()

    async def get(self, path: str, **params: Any) -> Any:
        try:
            response = await self.client.get(f"/api/v1{path}", params=params)
            response.raise_for_status()
            return response.json()
        except httpx.HTTPStatusError as exc:
            raise CoreUnavailable(f"{path} returned {exc.response.status_code}") from exc
        except (httpx.HTTPError, ValueError) as exc:
            raise CoreUnavailable(f"{path} failed: {type(exc).__name__}") from exc
