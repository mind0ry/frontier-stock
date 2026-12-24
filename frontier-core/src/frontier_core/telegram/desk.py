"""Telegram에서 core에 보내는 요청: 질문, 업무 지시, 회의 요청, 모의 계좌의 출금 예정 금액과 입출금 기록만 있다.

core 토큰은 모든 API를 쓸 수 있으므로 여기서 범위를 좁힌다. 투자 판단의 승인·실행, 정책, 주문 기능은 두지 않는다.
출금 예정 금액은 사용자 지시(2026-12-24)로 넣었다. 모의 계좌에만 적용되고 가상 매도 주문만 만든다.
"""

import re
from typing import Any

import httpx

from frontier_core.telegram.reader import CoreReader, CoreUnavailable

EMPLOYEES = {
    "cio": "투자총괄", "market-analyst": "시장 분석가", "company-analyst": "기업 분석가", "risk-manager": "리스크 관리자",
    "strategy-researcher": "전략 연구원",
}
DEFAULT_EMPLOYEE = "cio"
DEFAULT_PARTICIPANTS = ["market-analyst", "company-analyst", "risk-manager"]
# 줄여 부르는 말. "전략 계좌는?" 같은 질문과 헷갈리지 않게 뒤에 쉼표나 콜론이 있을 때만 직원으로 본다
_SHORT = {"총괄": "cio", "cio": "cio", "시장": "market-analyst", "기업": "company-analyst", "리스크": "risk-manager",
          "전략": "strategy-researcher"}
_FULL = {name.replace(" ", ""): key for key, name in EMPLOYEES.items()}
_NAMES = "|".join(name.replace(" ", " ?") for name in EMPLOYEES.values())
_FULL_PATTERN = re.compile(rf"({_NAMES})(?:님)?(?:에게|한테)?(?:\s*[,:]\s*|\s+|$)")
_SHORT_PATTERN = re.compile(rf"({'|'.join(_SHORT)})\s*[,:]\s*", re.IGNORECASE)
# 답변을 만드는 데 걸리는 시간까지 기다린다
ASK_TIMEOUT_SECONDS = 180


def split_employee(text: str) -> tuple[str | None, str]:
    """글 맨 앞에서 부른 직원과 나머지 글. 부르지 않았으면 (None, 전체)."""
    text = text.strip()
    if m := _FULL_PATTERN.match(text):
        return _FULL[m[1].replace(" ", "")], text[m.end():].strip()
    if m := _SHORT_PATTERN.match(text):
        return _SHORT[m[1].lower()], text[m.end():].strip()
    return None, text


def split_participants(text: str) -> tuple[list[str], str]:
    """"기업 분석가, 리스크 관리자: 주제"에서 참석자와 주제를 나눈다. 앞부분이 모두 직원 이름일 때만 참석자로 본다."""
    head, colon, topic = text.partition(":")
    if colon:
        names = [n.strip().removesuffix("님") for n in head.split(",")]
        ids = [_FULL.get(n.replace(" ", "")) or _SHORT.get(n.lower()) for n in names]
        if all(ids):
            return list(dict.fromkeys(i for i in ids if i)), topic.strip()
    return DEFAULT_PARTICIPANTS, text.strip()


class Desk:
    """지금 대화 중인 직원을 기억하고 요청을 보낸다. 봇을 다시 켜면 core에 저장된 마지막 Telegram 대화를 잇는다."""

    def __init__(self, reader: CoreReader):
        self._reader = reader
        self._employee: str | None = None
        # 직원 → 이어 갈 대화 ID
        self._conversations: dict[str, str] = {}
        self._loaded = False

    async def _load(self) -> None:
        if self._loaded:
            return
        rows = [c for c in await self._reader.get("/conversations", limit=200) if c["channel"] == "telegram" and c["status"] == "open"]
        for row in rows:  # 최근에 쓴 대화부터 온다
            self._conversations.setdefault(row["employee_id"], row["id"])
        self._employee = self._employee or (rows[0]["employee_id"] if rows else DEFAULT_EMPLOYEE)
        self._loaded = True

    async def _post(self, path: str, body: dict[str, Any], key: str | None = None, timeout: float = 15) -> Any:
        try:
            response = await self._reader.client.post(
                f"/api/v1{path}", json=body, headers={"Idempotency-Key": key} if key else {}, timeout=timeout)
            response.raise_for_status()
            return response.json()
        except httpx.HTTPStatusError as exc:
            raise CoreUnavailable(f"{path} returned {exc.response.status_code}") from exc
        except (httpx.HTTPError, ValueError) as exc:
            raise CoreUnavailable(f"{path} failed: {type(exc).__name__}") from exc

    async def current(self) -> str:
        await self._load()
        return self._employee or DEFAULT_EMPLOYEE

    async def switch(self, employee_id: str) -> None:
        await self._load()
        self._employee = employee_id

    async def start_over(self) -> str:
        """지금 직원과 새 대화를 시작한다."""
        employee_id = await self.current()
        created = await self._post("/conversations", {"employee_id": employee_id, "title": "Telegram 대화", "channel": "telegram"})
        self._conversations[employee_id] = created["id"]
        return employee_id

    async def ask(self, text: str, key: str) -> tuple[str, dict[str, Any]]:
        """반환: (답한 직원, 답변 메시지). key가 같으면 다시 보내도 한 번만 묻는다."""
        employee_id = await self.current()
        if employee_id not in self._conversations:
            await self.start_over()
        # 답을 기다리는 동안 직원을 바꿔도 이 질문은 처음 고른 대화로 간다
        exchange = await self._post(f"/conversations/{self._conversations[employee_id]}/messages", {"content": text}, key,
                                    ASK_TIMEOUT_SECONDS)
        return employee_id, exchange["reply"]

    async def order(self, employee_id: str, instruction: str, key: str) -> dict[str, Any]:
        title = " ".join(instruction.split())[:80]
        return await self._post("/tasks", {"employee_id": employee_id, "kind": "directive", "title": title, "instruction": instruction,
                                           "priority": 7, "dedupe_key": key})

    async def reserve(self, account_id: str, amount: str, note: str | None = None) -> dict[str, Any]:
        """모의 계좌의 출금 예정 금액을 정한다(0이면 해제)."""
        return await self._post(f"/market/paper-accounts/{account_id}/reserve", {"amount": amount, "note": note}, timeout=60)

    async def withdrawn(self, account_id: str, amount: str | None, key: str) -> dict[str, Any]:
        """실제로 출금했다고 기록한다. amount가 없으면 출금 예정 금액 전부. key가 같으면 한 번만 기록된다."""
        return await self._post(f"/market/paper-accounts/{account_id}/withdrawals", {"amount": amount, "note": "Telegram 기록"}, key,
                                timeout=60)

    async def deposited(self, account_id: str, amount: str, key: str) -> dict[str, Any]:
        """계좌에 돈을 더 넣었다고 기록한다. key가 같으면 한 번만 기록된다."""
        return await self._post(f"/market/paper-accounts/{account_id}/deposits", {"amount": amount, "note": "Telegram 기록"}, key,
                                timeout=60)

    async def meet(self, participants: list[str], topic: str) -> dict[str, Any]:
        return await self._post("/meetings", {"topic": topic, "participants": participants, "background": True})
