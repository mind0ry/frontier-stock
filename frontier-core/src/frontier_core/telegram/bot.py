"""Telegram 봇 프로세스 (`python -m frontier_core.telegram.bot`): 허용된 사용자의 개인 대화에서만
조회 명령과 직원 대화·업무 지시·회의 요청을 처리하고,
끝난 결과와 새 알림, 매일 보고를 보낸다.

토큰 하나로 long polling은 한 곳에서만 할 수 있다(운영과 개발을 동시에 켜지 않는다). 토큰은 로그에 남기지 않는다.
"""

import asyncio
import logging
import signal
import sys
from collections.abc import Awaitable, Callable
from datetime import datetime, time, timezone

from telegram import BotCommand, BotCommandScopeChat, LinkPreviewOptions, Update
from telegram.constants import ChatAction
from telegram.error import InvalidToken, TelegramError
from telegram.ext import Application, ApplicationBuilder, CommandHandler, ContextTypes, Defaults, MessageHandler, filters
from telegram.request import BaseRequest

from frontier_core.config import Settings, get_settings
from frontier_core.observability import JsonFormatter, configure_logging
from frontier_core.telegram import alerts, messages
from frontier_core.telegram.desk import EMPLOYEES, Desk, split_employee, split_participants
from frontier_core.telegram.reader import CoreReader, CoreUnavailable
from frontier_core.telegram.withdraw import Withdrawals

logger = logging.getLogger("core.telegram")
MENU = [BotCommand("task", "직원에게 업무 지시"), BotCommand("meeting", "직원 회의 열기"), BotCommand("results", "최근 업무·회의 결과"),
        BotCommand("new", "새 대화 시작"), BotCommand("status", "시스템 상태"), BotCommand("accounts", "모의투자 수익"),
        BotCommand("holdings", "보유 종목"), BotCommand("withdraw", "출금 예정 금액"),
        BotCommand("decisions", "최근 투자 판단"), BotCommand("report", "오늘 요약"),
        BotCommand("week", "한 주 요약")]
# 텔레그램이 "입력 중" 표시를 지우는 5초보다 짧게
TYPING_SECONDS = 4


class RedactingFormatter(JsonFormatter):
    """라이브러리가 남기는 주소·오류에 토큰이 섞여도 지운다."""

    def __init__(self, secret: str):
        super().__init__()
        self._secret = secret

    def format(self, record: logging.LogRecord) -> str:
        return super().format(record).replace(self._secret, "***")


async def status_text(reader: CoreReader) -> str:
    async def optional(path: str) -> list[dict] | None:
        try:
            return await reader.get(path)
        except CoreUnavailable:  # 분석 서비스가 멈춰도 나머지 상태는 보여 준다
            return None

    return messages.status(await reader.get("/system"), await reader.get("/market/execution", limit=1),
                           await optional("/market/data-status"), await optional("/market/job-schedules"))


async def holdings_text(reader: CoreReader) -> str:
    return messages.holdings(await reader.get("/market/paper-accounts"))


async def accounts_text(reader: CoreReader) -> str:
    return messages.accounts(await reader.get("/market/paper-accounts"))


async def decisions_text(reader: CoreReader) -> str:
    return messages.decisions(await reader.get("/decisions", limit=50))


async def _summary(reader: CoreReader, make: Callable[..., str]) -> str:
    accounts = await reader.get("/market/paper-accounts")
    histories = [(a, (await reader.get(f"/market/paper-accounts/{a['id']}/equity"))["points"]) for a in accounts]
    return make(datetime.now(timezone.utc), histories, await reader.get("/decisions", limit=200))


async def report_text(reader: CoreReader) -> str:
    return await _summary(reader, messages.report)


async def weekly_text(reader: CoreReader) -> str:
    return await _summary(reader, messages.weekly)


def is_ceo_request(task: dict) -> bool:
    """CEO가 결과를 기다리는 업무: 모든 회의와 이 봇에서 지시한 업무."""
    return task["kind"] == "meeting" or (task["dedupe_key"] or "").startswith("telegram:")


async def results_text(reader: CoreReader) -> str:
    return messages.results([t for t in await reader.get("/tasks", origin="ceo", limit=200) if is_ceo_request(t)][:5], EMPLOYEES)


async def _typing(update: Update) -> None:
    while True:
        try:
            await update.effective_chat.send_action(ChatAction.TYPING)
        except TelegramError:
            pass
        await asyncio.sleep(TYPING_SECONDS)


def build_application(token: str, user_id: int, reader: CoreReader, request: BaseRequest | None = None) -> Application:
    """request는 테스트에서 실제 Telegram 대신 쓸 통신 객체."""
    builder = ApplicationBuilder().token(token).defaults(Defaults(link_preview_options=LinkPreviewOptions(is_disabled=True)))
    if request is not None:
        builder = builder.request(request).get_updates_request(request)
    app = builder.build()
    # 다른 사람, 그룹 대화, 수정된 메시지는 답하지 않고 무시한다
    allowed = filters.User(user_id) & filters.ChatType.PRIVATE & filters.UpdateType.MESSAGE

    def answer(make: Callable[[CoreReader], Awaitable[str]]):
        async def handler(update: Update, _: ContextTypes.DEFAULT_TYPE) -> None:
            try:
                text = await make(reader)
            except CoreUnavailable as exc:
                logger.warning("core unavailable: %s", exc)
                text = "서버에서 자료를 읽지 못했습니다. 잠시 후 다시 시도해 주세요."
            await update.effective_message.reply_text(messages.fit(text))
        return handler

    desk = Desk(reader)
    withdrawals = Withdrawals(reader, desk)

    def key(update: Update) -> str:
        # 메시지 번호는 봇마다 1부터 시작하므로 시각을 함께 쓴다
        message = update.effective_message
        return f"telegram:{int(message.date.timestamp())}:{message.message_id}"

    async def chat(update: Update) -> str:
        # 출금하겠다는 말은 직원에게 묻지 않고 계좌와 금액을 되묻는다
        if (answer_text := await withdrawals.talk(update.effective_message.text, key(update))) is not None:
            return answer_text
        employee_id, question = split_employee(update.effective_message.text)
        if employee_id:
            await desk.switch(employee_id)
            if not question:
                return f"이제 {messages.with_particle(EMPLOYEES[employee_id])} 대화합니다. 궁금한 것을 보내세요."
        answered_by, reply = await desk.ask(question, key(update))
        return messages.reply(EMPLOYEES[answered_by], reply)

    async def new(_: Update) -> str:
        return f"{messages.with_particle(EMPLOYEES[await desk.start_over()])} 새 대화를 시작합니다. 앞 대화 내용은 잇지 않습니다."

    def argument(update: Update) -> str:
        return "".join(update.effective_message.text.split(maxsplit=1)[1:]).strip()

    async def order(update: Update) -> str:
        employee_id, instruction = split_employee(argument(update))
        if not instruction:
            return "할 일을 함께 써 주세요.\n예) /task 기업 분석가, 삼성전자 최근 공시 정리해 줘"
        employee_id = employee_id or await desk.current()
        await desk.order(employee_id, instruction, key(update))
        return f"{EMPLOYEES[employee_id]}에게 맡겼습니다. 끝나면 결과를 보내겠습니다."

    async def meet(update: Update) -> str:
        participants, topic = split_participants(argument(update))
        if not topic:
            return "주제를 함께 써 주세요.\n예) /meeting 반도체 비중을 늘릴까"
        if len(participants) < 2:
            return "회의에는 직원이 두 명 이상 필요합니다."
        await desk.meet(participants, topic)
        return f"회의를 시작합니다. 참석: {', '.join(EMPLOYEES[p] for p in participants)}\n끝나면 결론을 보내겠습니다."

    async def withdraw(update: Update) -> str:
        return await withdrawals.command(argument(update))

    def talk(make: Callable[[Update], Awaitable[str]]):
        async def handler(update: Update, _: ContextTypes.DEFAULT_TYPE) -> None:
            typing = asyncio.create_task(_typing(update))
            try:
                text = await make(update)
            except CoreUnavailable as exc:
                logger.warning("core request failed: %s", exc)
                text = "요청을 처리하지 못했습니다. 잠시 후 다시 보내 주세요."
            finally:
                typing.cancel()
            for part in messages.parts(text):
                await update.effective_message.reply_text(part)
        return handler

    async def help_text(_: CoreReader) -> str:
        return messages.HELP

    for name, make in {"status": status_text, "accounts": accounts_text, "holdings": holdings_text,
                       "decisions": decisions_text, "report": report_text, "week": weekly_text,
                       "results": results_text}.items():
        app.add_handler(CommandHandler(name, answer(make), filters=allowed))
    for name, make in {"task": order, "meeting": meet, "new": new, "withdraw": withdraw}.items():
        app.add_handler(CommandHandler(name, talk(make), filters=allowed))
    # 답변을 기다리는 동안에도 다른 명령에 답할 수 있게 기다리지 않는다
    app.add_handler(MessageHandler(allowed & filters.TEXT & ~filters.COMMAND, talk(chat), block=False))
    app.add_handler(MessageHandler(allowed, answer(help_text)))

    async def on_error(_: object, context: ContextTypes.DEFAULT_TYPE) -> None:
        logger.error("telegram handler failed: %s", context.error)

    app.add_error_handler(on_error)
    return app


def report_due(previous: datetime, now: datetime, report_time: str) -> bool:
    """previous와 now 사이에 보고 시각이 지났는지. 봇을 다시 켜도 이미 지난 보고를 또 보내지 않는다."""
    if not report_time:
        return False
    target = datetime.combine(now.astimezone(messages.KST).date(), time.fromisoformat(report_time), messages.KST)
    return previous < target <= now


class Notifier:
    """주기마다 알림과 매일 보고를 확인한다. 전송에 실패하면 상태를 바꾸지 않아 다음 주기에 다시 보낸다."""

    def __init__(self, reader: CoreReader, send: Callable[[str], Awaitable[object]], report_time: str, now: datetime,
                 slow_every: int = 10):
        self._reader, self._send, self._report_time = reader, send, report_time
        # 천천히 변하는 항목(시세 날짜·점검, 연구 결과)은 slow_every번에 한 번만 읽는다
        self._slow_every, self._ticks = slow_every, 0
        self._settings: dict = {}
        self._state = alerts.State()
        # 이미 보냈거나 봇을 켜기 전에 끝난 업무·회의
        self._delivered: set[str] | None = None
        self._reported_until = now

    async def tick(self, now: datetime) -> None:
        try:
            # 화면에서 바꾼 알림 설정. 읽지 못하면 앞서 읽은 것을 쓴다
            self._settings = await self._reader.get("/control/notifications")
        except CoreUnavailable:
            pass
        muted = frozenset(self._settings.get("muted", []))
        lines, state = alerts.compare(self._state, await alerts.collect(self._reader, self._ticks % self._slow_every == 0), muted)
        self._ticks += 1
        if lines:
            await self._send(messages.fit("\n".join(lines)))
        self._state = state
        await self._deliver_results()
        if report_due(self._reported_until, now, self._report_time):
            # 토요일에는 한 주 요약을 보내고, 새 기록이 없는 일요일은 쉰다
            weekday = now.astimezone(messages.KST).weekday()
            wanted = self._settings.get("weekly_report" if weekday == 5 else "daily_report", True)
            if weekday < 6 and wanted:
                await self._send(messages.fit(await (weekly_text if weekday == 5 else report_text)(self._reader)))
        self._reported_until = now


    async def _deliver_results(self) -> None:
        tasks = [t for t in await self._reader.get("/tasks", status="succeeded", origin="ceo", limit=200) if is_ceo_request(t)]
        if self._delivered is None:
            self._delivered = {t["id"] for t in tasks}
        for task in reversed(tasks):  # 먼저 지시한 것부터
            if task["id"] in self._delivered:
                continue
            for part in messages.parts(messages.result(task, EMPLOYEES.get(task["employee_id"], task["employee_id"]))):
                await self._send(part)
            self._delivered.add(task["id"])


async def run(settings: Settings, stop: asyncio.Event) -> None:
    user_id = int(settings.telegram_allowed_user_id)
    reader = CoreReader(settings.core_url, settings.api_token)
    app = build_application(settings.telegram_bot_token.get_secret_value(), user_id, reader)
    try:
        async with app:
            await app.start()
            # 꺼져 있던 동안 쌓인 명령에는 뒤늦게 답하지 않는다
            await app.updater.start_polling(allowed_updates=[Update.MESSAGE], drop_pending_updates=True)
            logger.info("telegram bot started")
            try:
                await app.bot.set_my_commands(MENU, scope=BotCommandScopeChat(user_id))
            except TelegramError as exc:  # 사용자가 아직 /start를 보내지 않았을 때 등
                logger.warning("command menu not set: %s", exc)
            notifier = Notifier(reader, lambda text: app.bot.send_message(user_id, text), settings.telegram_report_time,
                                datetime.now(timezone.utc))
            while not stop.is_set():
                try:
                    await notifier.tick(datetime.now(timezone.utc))
                except (TelegramError, CoreUnavailable) as exc:
                    logger.warning("notification will be retried: %s", exc)
                except Exception:
                    logger.exception("notification failed")
                try:
                    await asyncio.wait_for(stop.wait(), timeout=settings.telegram_poll_seconds)
                except TimeoutError:
                    pass
            await app.updater.stop()
            await app.stop()
    finally:
        await reader.aclose()


async def main() -> int:
    configure_logging()
    settings = get_settings()
    token = settings.telegram_bot_token.get_secret_value()
    if not token or not settings.telegram_allowed_user_id.isdecimal():
        logger.error("TELEGRAM_BOT_TOKEN and numeric TELEGRAM_ALLOWED_USER_ID are required")
        return 1
    logging.getLogger().handlers[0].setFormatter(RedactingFormatter(token))
    # httpx는 요청 주소(토큰 포함)를 INFO로 남긴다
    logging.getLogger("httpx").setLevel(logging.WARNING)
    stop = asyncio.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        try:
            asyncio.get_running_loop().add_signal_handler(sig, stop.set)
        except NotImplementedError:  # Windows 로컬 실행
            pass
    try:
        await run(settings, stop)
    except InvalidToken:
        logger.error("Telegram rejected the bot token")
        return 1
    except Exception:
        # 처리하지 않으면 토큰이 든 오류가 그대로 출력될 수 있다
        logger.exception("telegram bot stopped")
        return 1
    logger.info("telegram bot stopped")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
