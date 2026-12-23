"""서비스 토큰 교체 범위·복구와 Telegram ID 점검을 외부 서비스 없이 검증한다."""

import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch

from infra.scripts import check_telegram
from infra.scripts import rotate_service_token as rotation
from infra.scripts import seed_dart_memory as market_memory


class RotationTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.env_file = Path(directory.name) / ".env"
        self.original = b"# test\r\nMEMORY_API_TOKEN=old-test-token\r\nOTHER=unchanged\r\n"
        self.env_file.write_bytes(self.original)
        self.backup = self.env_file.with_name(".env.token-rotation.bak")
        self.compose = Mock(spec=rotation.Compose)
        self.compose.configuration.side_effect = [
            {"memory": {"environment": {"API_TOKEN": "${MEMORY_API_TOKEN:?run bootstrap}"}},
             "core-worker": {"environment": ["MEMORY_API_TOKEN=${MEMORY_API_TOKEN}"]},
             "core": {"environment": {"MEMORY_API_TOKEN": "${MEMORY_API_TOKEN}"}}, "postgres": {}},
            {"memory": {"environment": {"API_TOKEN": "old-test-token"}}},
        ]
        def run(args):
            if args[0] != "ps":
                return ""
            return "memory\ncore-worker\npostgres\n" + ("core\n" if "--all" in args else "")

        self.compose.run.side_effect = run

    def test_only_running_token_consumers_are_recreated(self):
        with redirect_stdout(io.StringIO()):
            rotation.rotate(self.compose, self.env_file, "memory")

        self.assertNotEqual(self.env_file.read_bytes(), self.original)
        self.assertTrue(self.env_file.read_bytes().endswith(b"\r\nOTHER=unchanged\r\n"))
        calls = [entry.args[0] for entry in self.compose.run.call_args_list]
        self.assertEqual(calls[2], ["stop", "memory", "core-worker"])
        self.assertEqual(calls[3][:2], ["up", "--no-start"])
        self.assertEqual(calls[3][-1], "core")
        self.assertEqual(calls[4][-2:], ["memory", "core-worker"])
        self.assertEqual(self.compose.verify.call_args.args[-1], "old-test-token")
        self.assertFalse(self.backup.exists())

    def test_verification_failure_restores_the_original_file(self):
        self.compose.verify.side_effect = [None, rotation.RotationError("probes failed"), None]
        with redirect_stdout(io.StringIO()), self.assertRaisesRegex(rotation.RotationError, "기존 토큰과 서비스를 복구"):
            rotation.rotate(self.compose, self.env_file, "memory")

        self.assertEqual(self.env_file.read_bytes(), self.original)
        self.assertFalse(self.backup.exists())
        self.assertEqual(self.compose.verify.call_args.args[-2], "old-test-token")

    def test_failed_recovery_retains_backup_and_excludes_a_second_rotation(self):
        self.compose.verify.side_effect = [None, rotation.RotationError("new failed"), rotation.RotationError("old failed")]
        with redirect_stdout(io.StringIO()), self.assertRaisesRegex(rotation.RotationError, "자동 복구 실패"):
            rotation.rotate(self.compose, self.env_file, "memory")

        self.assertEqual(self.backup.read_bytes(), self.original)
        with self.assertRaises(FileExistsError):
            rotation.rotate(self.compose, self.env_file, "memory")

    def test_rejects_duplicate_dotenv_definition(self):
        with self.assertRaises(rotation.RotationError):
            rotation.replace_token(self.original + b"MEMORY_API_TOKEN=duplicate\n", "MEMORY_API_TOKEN", "value")


class MarketMemoryTests(unittest.TestCase):
    def test_sec_reference_requires_public_filing_url(self):
        row = {"source": "sec_edgar", "synthetic": False, "category": "earnings", "title": "Example 10-Q",
               "url": "https://www.sec.gov/Archives/edgar/data/320193/000032019326000001/0000320193-26-000001-index.htm",
               "published_at": "2026-03-26T21:00:00Z", "observed_at": "2026-03-27T00:00:00Z",
               "available_at": "2026-03-26T21:03:00Z", "case_id": "case", "date_only": False}
        document = market_memory.disclosure(row, "XNAS:AAPL", "sec_edgar")
        self.assertEqual(document["source_ref"], row["url"])
        self.assertIn("공시 접수일 2026-03-26", document["text"])
        self.assertIsNone(market_memory.disclosure({**row, "url": row["url"].replace("www.sec.gov", "example.invalid")},
                                                   "XNAS:AAPL", "sec_edgar"))


class TelegramTests(unittest.TestCase):
    def test_reads_only_setup_keys(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / ".env"
            path.write_text("DB_PASSWORD=placeholder\nTELEGRAM_BOT_TOKEN='100:unit_fake'\nTELEGRAM_ALLOWED_USER_ID=55\n")
            self.assertEqual(check_telegram.read_settings(path), {"TELEGRAM_BOT_TOKEN": "100:unit_fake", "TELEGRAM_ALLOWED_USER_ID": "55"})

    def test_uses_private_start_sender_id_only(self):
        payload = [
            {"message": {"chat": {"type": "private", "id": 999}, "from": {"id": 55}, "text": "/start data"}},
            {"message": {"chat": {"type": "group"}, "from": {"id": 66}, "text": "/start"}},
            {"message": {"chat": {"type": "private"}, "from": {"id": 77, "is_bot": True}, "text": "/start"}},
            {"message": {"chat": {"type": "private"}, "from": {"id": 88}, "text": "hello"}},
        ]
        self.assertEqual(check_telegram.start_user_ids(payload), [55])

    def test_status_messages_exclude_token_and_raw_response(self):
        with patch.object(check_telegram, "HTTPSConnection") as transport:
            transport.return_value.getresponse.return_value.status = 401
            with self.assertRaises(check_telegram.TelegramError) as error:
                check_telegram.bot_api("100:unit_fake", "getMe")
            self.assertNotIn("unit_fake", str(error.exception))
            transport.return_value.getresponse.return_value = io.BytesIO(json.dumps({"ok": True, "result": []}).encode())
            transport.return_value.getresponse.return_value.status = 200
            self.assertEqual(check_telegram.bot_api("100:unit_fake", "getUpdates"), [])
            transport.return_value.request.assert_called_with("POST", "/bot100:unit_fake/getUpdates", body=b"")
