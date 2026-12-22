"""개인 Telegram 봇의 연결과 /start를 보낸 사용자의 숫자 ID를 확인한다."""

import argparse
import json
import re
from http.client import HTTPException, HTTPSConnection
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
KEYS = {"TELEGRAM_BOT_TOKEN", "TELEGRAM_ALLOWED_USER_ID"}


class TelegramError(Exception):
    pass


def read_settings(path):
    values = {}
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        raw_key, equals, value = line.partition("=")
        key = raw_key.strip().removeprefix("export ").strip()
        if equals and key in KEYS:
            if key in values:
                raise TelegramError(f"환경 파일에 {key}가 두 번 정의돼 있습니다.")
            values[key] = value.strip().strip("\"'")
    return values


def bot_api(token, method):
    connection = HTTPSConnection("api.telegram.org", timeout=10)
    try:
        connection.request("POST", f"/bot{token}/{method}", body=b"")
        response = connection.getresponse()
        if response.status == 409:
            raise TelegramError("이미 웹훅 또는 다른 폴링이 동작 중입니다. 사용 중인 연결을 확인한 뒤 다시 점검하세요.")
        if response.status != 200:
            raise TelegramError(f"Telegram 요청 실패 (HTTP {response.status}).")
        body = json.load(response)
        if not body.get("ok"):
            raise TelegramError("Telegram이 요청을 처리하지 못했습니다.")
        return body["result"]
    except (OSError, HTTPException, ValueError, KeyError, AttributeError):
        raise TelegramError("Telegram 응답을 확인할 수 없습니다.") from None
    finally:
        connection.close()


def start_user_ids(updates):
    users = set()
    for update in updates:
        message = update.get("message") or {}
        sender = message.get("from") or {}
        command = (message.get("text") or "").split(maxsplit=1)
        if (message.get("chat", {}).get("type") == "private" and not sender.get("is_bot")
                and command and command[0].partition("@")[0] == "/start" and type(sender.get("id")) is int):
            users.add(sender["id"])
    return sorted(users)


def main():
    parser = argparse.ArgumentParser(description="Telegram 봇 토큰과 개인 사용자 ID 확인")
    parser.add_argument("--env-file", type=Path, default=ROOT / ".env")
    args = parser.parse_args()
    try:
        settings = read_settings(args.env_file)
        token = settings.get("TELEGRAM_BOT_TOKEN", "")
        if not re.fullmatch(r"[0-9]+:[A-Za-z0-9_-]+", token):
            raise TelegramError("환경 파일의 TELEGRAM_BOT_TOKEN을 확인하세요.")
        expected = settings.get("TELEGRAM_ALLOWED_USER_ID", "")
        if expected and not re.fullmatch(r"[1-9][0-9]*", expected):
            raise TelegramError("TELEGRAM_ALLOWED_USER_ID에는 개인 계정의 숫자 ID를 넣으세요.")
        bot = bot_api(token, "getMe")
        print(f"Telegram 봇 연결 정상 @{bot['username']}")
        # offset을 넘기지 않아 대기 중인 메시지를 소비 처리하지 않는다.
        users = start_user_ids(bot_api(token, "getUpdates"))
        if not users:
            raise TelegramError("봇의 개인 대화에서 Start를 누르거나 /start를 보낸 뒤 다시 실행하세요.")
        if expected and int(expected) not in users:
            raise TelegramError("설정한 사용자 ID의 /start를 찾지 못했습니다.")
        if expected:
            print("설정한 Telegram 사용자 ID를 확인했습니다.")
        elif len(users) == 1:
            print(f"TELEGRAM_ALLOWED_USER_ID={users[0]}")
        else:
            raise TelegramError("여러 계정의 /start가 있습니다. 본인 계정에서 새로 만든 개인용 봇으로 확인하세요.")
    except (OSError, TypeError, KeyError, AttributeError, TelegramError) as exc:
        reason = str(exc) if isinstance(exc, TelegramError) else "환경 파일 또는 Telegram 응답을 확인할 수 없습니다."
        parser.exit(1, f"{reason}\n")


if __name__ == "__main__":
    main()
