"""알림 설정 읽기·쓰기와 제어 기록.

알림 종류(ALERTS)는 Telegram 봇이 보내는 알림의 묶음이다. 
끈 종류는 봇이 보내지 않을 뿐 상태는 계속 따라가므로, 다시 켰을 때 지난 일이 몰려오지 않는다.
"""

from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from frontier_core.control.models import AppSetting, ControlLog

NOTIFICATIONS = "notifications"
# 알림 종류 → 화면에 보여 줄 설명
ALERTS = {
    "services": "서비스가 멈추거나 다시 살아났을 때",
    "safety": "긴급 정지와 매수 차단",
    "stale": "시세가 2거래일 넘게 밀렸을 때",
    "quality": "시세가 틀리게 들어온 것 같을 때",
    "jobs": "수집·분석 작업 실패",
    "tasks": "직원 업무 실패",
    "decisions": "투자 판단 (제안·체결·실패)",
    "accounts": "전 종목 계좌의 종목 교체",
    "day_trade": "단타의 하루 결과와 손실 한도로 멈춤",
    "issue_trade": "이슈로 산 종목과 판 결과",
    "news": "보유 종목의 중요 공시",
    "reserve": "출금할 현금이 준비됐을 때",
    "studies": "조건 연구와 이슈별 대응 학습 완료",
    "backtests": "규칙 조합 비교 완료",
}
DEFAULT_NOTIFICATIONS: dict[str, Any] = {"muted": [], "daily_report": True, "weekly_report": True}


async def get_notifications(session: AsyncSession) -> dict[str, Any]:
    saved = await session.get(AppSetting, NOTIFICATIONS)
    value = {**DEFAULT_NOTIFICATIONS, **(saved.value if saved else {})}
    # 없어진 종류가 저장돼 있어도 무시한다
    value["muted"] = sorted(set(value["muted"]) & set(ALERTS))
    return value


async def set_notifications(session: AsyncSession, value: dict[str, Any], actor: str) -> dict[str, Any]:
    stmt = insert(AppSetting).values(key=NOTIFICATIONS, value=value)
    await session.execute(stmt.on_conflict_do_update(index_elements=["key"], set_={"value": stmt.excluded.value}))
    await record(session, actor, "notifications", value)
    await session.commit()
    return await get_notifications(session)


async def record(session: AsyncSession, actor: str, action: str, detail: dict[str, Any]) -> None:
    """제어 기록을 남긴다. 커밋은 호출자."""
    session.add(ControlLog(actor=actor, action=action, detail=detail))


async def recent(session: AsyncSession, limit: int) -> list[ControlLog]:
    return list(await session.scalars(select(ControlLog).order_by(ControlLog.created_at.desc()).limit(limit)))
