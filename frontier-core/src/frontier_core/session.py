"""CEO 화면 로그인 세션: 만료 시각과 서명만 담은 쿠키를 만들고 검증한다 (DB 저장 없음).

세션은 조회(GET)만 할 수 있다. 서명 키에 비밀번호와 API 토큰을 함께 쓰므로 둘 중 하나를 바꾸면 기존 세션이 모두 무효가 된다.
"""

import hashlib
import hmac
import time

from frontier_core.config import Settings

COOKIE = "frontier_session"
# 짧은 비밀번호로는 로그인 기능을 켜지 않는다 (bootstrap은 48자를 만든다)
MIN_PASSWORD_LENGTH = 16


def enabled(settings: Settings) -> bool:
    return len(settings.ceo_password) >= MIN_PASSWORD_LENGTH and bool(settings.api_token)


def _sign(expires: str, settings: Settings) -> str:
    key = hashlib.sha256(f"{settings.api_token}\n{settings.ceo_password}".encode()).digest()
    return hmac.new(key, f"session:{expires}".encode(), hashlib.sha256).hexdigest()


def issue(settings: Settings, now: float | None = None) -> str:
    expires = str(int((time.time() if now is None else now) + settings.session_hours * 3600))
    return f"{expires}.{_sign(expires, settings)}"


def is_valid(cookie: str | None, settings: Settings, now: float | None = None) -> bool:
    if not cookie or not enabled(settings):
        return False
    expires, _, signature = cookie.partition(".")
    if not hmac.compare_digest(signature.encode(), _sign(expires, settings).encode()):
        return False
    return int(expires) > (time.time() if now is None else now)


def password_matches(password: str, settings: Settings) -> bool:
    return hmac.compare_digest(password.encode(), settings.ceo_password.encode())
