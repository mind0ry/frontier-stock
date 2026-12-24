"""출금 예정 금액 대화: `/withdraw` 명령과 "50만원 출금할 거야" 같은 평소 말투를 처리한다. 모의 계좌에만 적용된다.

평소 말투는 잘못 알아들을 수 있으므로 바로 실행하지 않고 계좌와 금액을 되묻는다. "네"라고 답해야 실행한다.
"출금하면 어떻게 돼?" 같은 질문은 직원에게 넘긴다.
"출금했어", "50만원 입금했어"라고 알리면 되물은 뒤 계좌의 현금을 바꾸고 기록한다.
"""

import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any

from frontier_core.telegram.desk import Desk
from frontier_core.telegram.messages import WITHDRAW_USAGE, clip, deposit_result, money, reserve_result, reserves, withdrawal_result
from frontier_core.telegram.reader import CoreReader

UNITS = {"억": 10**8, "천만": 10**7, "백만": 10**6, "십만": 10**5, "만": 10**4, "천": 10**3, "백": 100, "": 1}
_NUMBER = r"\d[\d,]*(?:\.\d+)?"
_UNIT = "억|천만|백만|십만|만|천|백"
# 명령 뒤의 금액: 단위나 '원'이 없어도 된다. 숫자 바로 뒤에 다른 글자가 붙으면(예: 3번) 금액이 아니다
_LEADING = re.compile(rf"((?:{_NUMBER}\s*(?:{_UNIT})\s*)*(?:{_NUMBER})?)\s*(?:원|달러)?(?=\s|$)\s*(.*)$", re.S)
# 문장 속 금액: '1월'이나 '3종목'과 헷갈리지 않게 단위나 '원'이 있어야 한다
_INSIDE = re.compile(rf"((?:{_NUMBER}\s*(?:{_UNIT})\s*)+(?:{_NUMBER}(?=\s*(?:원|달러)))?|{_NUMBER}(?=\s*(?:원|달러)))")
_INTENT = re.compile(r"출금|인출|(?:돈|현금|원|만|억)[을은만]?\s*(?:좀\s*)?(?:뺄|빼)")
_QUESTION = re.compile(r"\?|어때|어떻|얼마|면\s|될까|되나|되니|가능|했|하지\s*마|않")
_RELEASE = re.compile(r"(?:출금|인출).*(?:취소|해제|안\s*(?:할|해)|풀어)")
_FINISHED = r"\s*(?:을|은)?\s*(?:다\s*|이미\s*)?(?:했|완료|끝)"
_DONE = re.compile(rf"(?:출금|인출){_FINISHED}")
_DEPOSITED = re.compile(rf"입금{_FINISHED}")
YES = {"네", "넵", "넹", "예", "응", "어", "ㅇㅇ", "ㅇ", "그래", "확인", "맞아", "좋아", "yes", "y", "ok"}
NO = {"아니", "아니요", "아니오", "아뇨", "취소", "ㄴㄴ", "no", "n"}
# 되물은 뒤 이 시간이 지나면 "네"라고 해도 실행하지 않는다
CONFIRM_SECONDS = 300


def _total(text: str) -> Decimal | None:
    try:
        return sum((Decimal(number.replace(",", "")) * UNITS[unit]
                    for number, unit in re.findall(rf"({_NUMBER})\s*({_UNIT})?", text)), Decimal(0))
    except InvalidOperation:
        return None


def parse_amount(text: str) -> tuple[Decimal | None, str]:
    """"1억 5000만 계좌 이름" → (150000000, "계좌 이름"). 금액으로 시작하지 않으면 (None, 원문)."""
    text = text.strip()
    match = _LEADING.match(text)
    return (_total(match[1]), match[2].strip()) if match and match[1].strip() else (None, text)


def spoken_request(text: str) -> Decimal | None:
    """출금하겠다는 말이면 금액, 출금을 그만두겠다는 말이면 0, 둘 다 아니면 None."""
    if "?" in text:
        return None
    if _RELEASE.search(text):
        return Decimal(0)
    if not _INTENT.search(text) or _QUESTION.search(text):
        return None
    amounts = _INSIDE.findall(text)
    # 금액이 둘 이상이면 어느 것인지 알 수 없다
    return _total(amounts[0]) if len(amounts) == 1 else None


def spoken_done(text: str, pattern: re.Pattern[str] = _DONE) -> tuple[bool, Decimal | None]:
    """이미 출금(pattern에 따라 입금)했다는 말인지와 그 금액. 금액을 말하지 않았으면 None."""
    if "?" in text or not pattern.search(text) or re.search(r"했으면|했다면|했을|했는지|했나|했니", text):
        return False, None
    amounts = _INSIDE.findall(text)
    return len(amounts) <= 1, _total(amounts[0]) if len(amounts) == 1 else None


def _squeeze(text: str) -> str:
    return re.sub(r"\s+", "", text).lower()


def find_accounts(accounts: list[dict[str, Any]], name: str) -> list[dict[str, Any]]:
    """이름이 똑같은 계좌가 있으면 그것만, 없으면 이름에 그 말이 들어간 계좌."""
    wanted = _squeeze(name)
    return [a for a in accounts if _squeeze(a["name"]) == wanted] or [a for a in accounts if wanted in _squeeze(a["name"])]


def in_currency(accounts: list[dict[str, Any]], text: str) -> list[dict[str, Any]]:
    """'원'이나 '달러'를 붙여 말했으면 그 통화의 계좌만. 맞는 계좌가 없으면 그대로 둔다."""
    spoken = re.search(rf"\d\s*(?:{_UNIT})?\s*(원|달러)", text)
    currency = {"원": "KRW", "달러": "USD"}[spoken[1]] if spoken else None
    return [a for a in accounts if a["currency"] == currency] or accounts


def mentioned_accounts(accounts: list[dict[str, Any]], text: str) -> list[dict[str, Any]]:
    """문장에 이름이 나온 계좌. "전 종목 규칙 2"처럼 더 긴 이름이 맞으면 그 안의 짧은 이름은 뺀다."""
    found = [a for a in accounts if _squeeze(a["name"]) in _squeeze(text)]
    return [a for a in found if not any(a is not b and _squeeze(a["name"]) in _squeeze(b["name"]) for b in found)]


@dataclass
class Pending:
    # 출금을 마쳤다는 기록(done)에서 None이면 출금 예정 금액 전부
    amount: Decimal | None
    # 아직 어느 계좌인지 모르면 None
    account: dict[str, Any] | None
    asked_at: float
    # reserve(잡아 두기) | withdrawal(이미 출금한 것 기록) | deposit(이미 입금한 것 기록)
    kind: str = "reserve"


class Withdrawals:
    def __init__(self, reader: CoreReader, desk: Desk, clock: Callable[[], float] = time.monotonic):
        self._reader, self._desk, self._clock = reader, desk, clock
        self._pending: Pending | None = None

    async def _accounts(self) -> list[dict[str, Any]]:
        return [a for a in await self._reader.get("/market/paper-accounts") if a.get("replay_clock") is None]

    async def _apply(self, account: dict[str, Any], amount: Decimal) -> str:
        return reserve_result(await self._desk.reserve(account["id"], format(amount, "f"), "Telegram 요청"))

    async def command(self, text: str) -> str:
        """/withdraw 뒤의 글. 형식이 정해져 있으므로 되묻지 않고 실행한다."""
        self._pending = None
        accounts = await self._accounts()
        if not text:
            return reserves(accounts)
        amount, name = parse_amount(text)
        if amount is None:
            return f"금액을 먼저 써 주세요.\n{WITHDRAW_USAGE}"
        matched = find_accounts(accounts, name) if name else accounts
        if len(matched) != 1:
            names = "\n".join(f"• {a['name']}" for a in (matched or accounts)[:20])
            return (f"어느 계좌인지 이름을 함께 써 주세요.\n{names}" if matched or not name
                    else f"'{clip(name, 40)}' 계좌를 찾지 못했습니다.\n{names}")
        return self._too_large(matched[0], amount) or await self._apply(matched[0], amount)

    async def talk(self, text: str, key: str) -> str | None:
        """평소 말투. 출금 이야기가 아니면 None(직원에게 넘긴다). key는 이 메시지의 번호로, 같은 출금을 두 번 기록하지 않게 한다."""
        pending, self._pending = self._pending, None
        if pending and self._clock() - pending.asked_at > CONFIRM_SECONDS:
            pending = None
        word = text.strip().rstrip(".!~ ").lower()
        if pending:
            if word in NO:
                return "알겠습니다. 아무것도 바꾸지 않았습니다."
            if pending.account and word in YES:
                if pending.kind != "reserve":
                    record, tell = ((self._desk.withdrawn, withdrawal_result) if pending.kind == "withdrawal"
                                    else (self._desk.deposited, deposit_result))
                    return tell(await record(pending.account["id"], format(pending.amount, "f"), key))
                return await self._apply(pending.account, pending.amount)
            if pending.account is None:
                if len(chosen := find_accounts(await self._accounts(), word)) == 1:
                    return self._ask(chosen[0], pending.amount, pending.kind)
                if word in YES or len(chosen) > 1:
                    self._pending = pending
                    return "계좌 이름을 그대로 보내 주세요. 그만두려면 \"취소\"라고 답해 주세요."
        deposited, amount = spoken_done(text, _DEPOSITED)
        if deposited:
            if not amount:
                return "입금한 금액을 함께 써 주세요.\n예) 모멘텀 계좌에 50만원 입금했어"
            accounts = await self._accounts()
            return self._choose(mentioned_accounts(accounts, text) or in_currency(accounts, text), amount, "deposit")
        done, amount = spoken_done(text)
        if done:
            accounts = await self._accounts()
            chosen = mentioned_accounts(accounts, text) or [a for a in accounts if Decimal(a.get("reserved_cash") or 0) > 0]
            if not chosen and amount is None:
                return "잡아 둔 출금 예정 금액이 없습니다. 출금한 금액을 함께 써 주세요.\n예) 모멘텀 계좌에서 50만원 출금했어"
            return self._choose(chosen or in_currency(accounts, text), amount, "withdrawal")
        amount = spoken_request(text)
        if amount is None:
            return None
        accounts = await self._accounts()
        if amount == 0:
            accounts = [a for a in accounts if Decimal(a.get("reserved_cash") or 0) > 0]
            if not accounts:
                return "잡아 둔 출금 예정 금액이 없습니다."
        return self._choose(mentioned_accounts(accounts, text) or in_currency(accounts, text), amount)

    def _choose(self, chosen: list[dict[str, Any]], amount: Decimal | None, kind: str = "reserve") -> str:
        """계좌가 하나로 정해지면 되묻고, 아니면 어느 계좌인지 묻는다."""
        if not chosen:
            return "등록된 모의 계좌가 없습니다."
        if len(chosen) == 1:
            return self._ask(chosen[0], amount, kind)
        self._pending = Pending(amount, None, self._clock(), kind)
        return "어느 계좌인가요? 이름을 보내 주세요.\n" + "\n".join(f"• {a['name']}" for a in chosen[:20])

    @staticmethod
    def _too_large(account: dict[str, Any], amount: Decimal) -> str | None:
        if amount <= Decimal(account["equity"]):
            return None
        return f"계좌 평가액({money(account['equity'], account['currency'])})보다 큰 금액은 잡아 둘 수 없습니다."

    def _ask_done(self, account: dict[str, Any], amount: Decimal | None) -> str:
        actual = Decimal(account.get("reserved_cash") or 0) if amount is None else amount
        if actual <= 0:
            return f"{account['name']}에 잡아 둔 금액이 없습니다. 출금한 금액을 함께 써 주세요."
        if actual > Decimal(account["cash"]):
            return (f"{account['name']}의 현금({money(account['cash'], account['currency'])})보다 많아 기록할 수 없습니다. "
                    "아직 매도가 끝나지 않았거나 금액이 다를 수 있습니다.")
        # 되묻는 동안 출금 예정 금액이 바뀌어도 화면에 보여 준 금액만 기록한다
        self._pending = Pending(actual, account, self._clock(), "withdrawal")
        return (f"{account['name']}에서 {money(actual, account['currency'])}을 실제로 출금한 것으로 기록할까요?\n"
                "계좌의 현금에서 빠집니다. \"네\"라고 답하면 기록합니다.")

    def _ask(self, account: dict[str, Any], amount: Decimal | None, kind: str = "reserve") -> str:
        if kind == "withdrawal":
            return self._ask_done(account, amount)
        if kind == "deposit":
            self._pending = Pending(amount, account, self._clock(), kind)
            return (f"{account['name']}에 {money(amount, account['currency'])}을 더 넣은 것으로 기록할까요?\n"
                    "\"네\"라고 답하면 계좌의 현금에 더합니다.")
        if refused := self._too_large(account, amount):
            return refused
        self._pending = Pending(amount, account, self._clock())
        if amount == 0:
            return f"{account['name']}에 잡아 둔 {money(account['reserved_cash'], account['currency'])}을 풀까요? \"네\"라고 답하면 풉니다."
        short = amount - Decimal(account["cash"])
        plan = (f"현금이 {money(short, account['currency'])} 모자라 보유 종목을 비중대로 조금씩 팝니다(가상 주문)." if short > 0
                else "현금이 충분해 팔지 않아도 됩니다.")
        return (f"{account['name']}에서 {money(amount, account['currency'])}을 출금 예정으로 잡아 둘까요?\n{plan}\n"
                "\"네\"라고 답하면 진행하고, 5분이 지나면 없던 일로 합니다.")
