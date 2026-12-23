"""analytics HTTP 클라이언트: 주문 검증에 쓸 최근 종가와 거래일 여부를 조회한다. 실패하면 None을 돌려주고 검증 규칙이 거절한다.

계약 기준: frontier-analytics/contracts/openapi-v1.json (소스 import 금지).
"""

import logging
from datetime import date
from decimal import Decimal
from typing import Any, Protocol

import httpx

from frontier_execution.config import Settings
from frontier_execution.risk.rules import Quote

logger = logging.getLogger(__name__)


class MarketData(Protocol):
    def quote(self, instrument_id: str, include_synthetic: bool) -> Quote | None: ...

    def is_session(self, calendar: str, day: date) -> bool | None: ...


class AnalyticsMarketData:
    def __init__(self, settings: Settings, transport: httpx.BaseTransport | None = None):
        headers = {"X-Caller-Service": "execution"}
        if settings.analytics_api_token:
            headers["Authorization"] = f"Bearer {settings.analytics_api_token}"
        self._client = httpx.Client(base_url=settings.analytics_url, timeout=settings.http_timeout_seconds,
                                    headers=headers, transport=transport)

    def _get(self, path: str, **params: Any) -> dict[str, Any] | None:
        try:
            response = self._client.get(path, params=params)
            response.raise_for_status()
            return response.json()
        except (httpx.HTTPError, ValueError) as exc:
            logger.warning("analytics request failed: %s %s", path, type(exc).__name__)
            return None

    def quote(self, instrument_id: str, include_synthetic: bool) -> Quote | None:
        body = self._get(f"/api/v1/instruments/{instrument_id}/context", include_synthetic=str(include_synthetic).lower())
        try:
            price = Decimal(str(body["indicators"]["close"]))
            if not price.is_finite() or price <= 0:
                return None
            volume = body["indicators"].get("avg_volume_20")
            volume = None if volume is None else Decimal(str(volume))
            return Quote(price, body["currency"], date.fromisoformat(body["last_trade_date"]), body["data_source"],
                         body["synthetic"], volume if volume is not None and volume.is_finite() else None,
                         body.get("asset_type"))
        except (TypeError, KeyError, ValueError, ArithmeticError):
            return None  # 일봉이 없거나 응답 형식이 다르다

    def is_session(self, calendar: str, day: date) -> bool | None:
        body = self._get(f"/api/v1/market-calendar/{calendar}/{day.isoformat()}")
        value = body.get("is_session") if isinstance(body, dict) else None
        return value if isinstance(value, bool) else None
