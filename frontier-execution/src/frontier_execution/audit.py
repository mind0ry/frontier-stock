"""감사 기록 추가 도우미. 상태 변경과 같은 트랜잭션에서 호출한다 (커밋은 호출자)."""

from typing import Any

from sqlalchemy.orm import Session

from frontier_execution.storage.models import AuditLog


def record(session: Session, event: str, actor: str, subject: object = None, **detail: Any) -> None:
    session.add(AuditLog(event=event, actor=actor, subject=None if subject is None else str(subject), detail=detail))
