"""CEO 화면 세션 API: 로그인(`POST /api/v1/session`), 확인(`GET`), 로그아웃(`DELETE`). 로그인한 브라우저는 조회만 할 수 있다."""

import asyncio
import logging

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, Field

from frontier_core import session
from frontier_core.api.deps import SettingsDep

router = APIRouter(prefix="/api/v1/session", tags=["session"])
logger = logging.getLogger(__name__)


class LoginRequest(BaseModel):
    password: str = Field(min_length=1, max_length=200)


class SessionOut(BaseModel):
    role: str = "viewer"


@router.post("", response_model=SessionOut)
async def login(body: LoginRequest, response: Response, settings: SettingsDep):
    if not session.enabled(settings):
        raise HTTPException(503, {"code": "login_disabled", "message": "CEO_PASSWORD is not set or too short"})
    if not session.password_matches(body.password, settings):
        logger.warning("CEO login failed")
        await asyncio.sleep(1)  # 연속 추측을 늦춘다
        raise HTTPException(401, {"code": "invalid_password", "message": "invalid password"})
    response.set_cookie(
        session.COOKIE, session.issue(settings), max_age=settings.session_hours * 3600, path="/api/",
        httponly=True, samesite="strict", secure=settings.session_cookie_secure,
    )
    return SessionOut()


@router.get("", response_model=SessionOut)
async def current():
    return SessionOut()


@router.delete("", status_code=204)
async def logout(response: Response):
    response.delete_cookie(session.COOKIE, path="/api/")
