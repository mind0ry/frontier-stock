"""내부 API 인증: `/api/` 경로는 `Authorization: Bearer <API_TOKEN>`이 맞아야 통과한다(상수 시간 비교).

헬스체크·지표·문서 경로는 인증하지 않는다. `AUTH_DISABLED=true`는 단독 개발·테스트 전용이며 운영 오버레이에서는 쓰지 않는다.
CEO 화면은 토큰 대신 로그인 쿠키를 쓴다. 조회(GET)는 모두 되고, 바꾸는 요청은 제어 경로(`/api/v1/control/`)에만 할 수 있다.
제어 요청에는 `X-Frontier-Control: 1` 헤더가 있어야 한다. 다른 사이트의 페이지는 이 헤더를 붙여 보낼 수 없다(쿠키도 SameSite=Strict).
로그인·로그아웃 경로만 인증 없이 통과한다.
토큰이 설정되지 않았고 인증도 꺼져 있지 않으면 503을 돌려 잘못된 배포를 드러낸다(열린 채로 두지 않음).
세 서비스가 비슷한 구조의 파일을 각자 가진다(소스 공유 금지, 로그인은 core에만 있다). `X-Caller-Service`는 로그용이며 신뢰하지 않는다.
"""

import hmac
import logging

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from frontier_core import session
from frontier_core.config import get_settings

PROTECTED_PREFIX = "/api/"
SESSION_PATH = "/api/v1/session"
CONTROL_PREFIX = "/api/v1/control/"
CONTROL_HEADER = "x-frontier-control"
logger = logging.getLogger(__name__)


def _error(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse({"detail": {"code": code, "message": message}}, status_code=status)


def check_token(header: str | None, expected: str) -> bool:
    if not header or not header.startswith("Bearer "):
        return False
    return hmac.compare_digest(header[len("Bearer ") :].encode(), expected.encode())


def install_auth(app: FastAPI) -> None:
    @app.middleware("http")
    async def require_token(request: Request, call_next):
        if not request.url.path.startswith(PROTECTED_PREFIX):
            return await call_next(request)
        settings = get_settings()
        if settings.auth_disabled:
            return await call_next(request)
        if not settings.api_token:
            return _error(503, "auth_not_configured", "API_TOKEN is not set (or set AUTH_DISABLED=true for dev)")
        if request.url.path == SESSION_PATH and request.method in ("POST", "DELETE"):
            return await call_next(request)
        if "authorization" not in request.headers and session.is_valid(request.cookies.get(session.COOKIE), settings):
            if request.method == "GET":
                return await call_next(request)
            if request.url.path.startswith(CONTROL_PREFIX) and request.headers.get(CONTROL_HEADER) == "1":
                return await call_next(request)
            return _error(403, "read_only_session", "web session can only read, except the control API")
        if not check_token(request.headers.get("authorization"), settings.api_token):
            logger.warning(
                "unauthorized request: %s %s caller=%s",
                request.method, request.url.path, request.headers.get("x-caller-service", "-"),
            )
            return _error(401, "unauthorized", "missing or invalid bearer token")
        return await call_next(request)
