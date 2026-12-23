"""Mac 상시 운영 도구의 알림 조건과 백업 정리 범위를 실제 Docker·launchd 없이 검증한다."""

import subprocess
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from infra.scripts import mac_service as mac


class MacServiceTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.commands, self.written, self.returncode = [], "20260101T190000Z", 0
        for name, value in {"ROOT": self.root, "HOME": self.root / "home", "run": self.fake_run}.items():
            patcher = patch.object(mac, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def fake_run(self, *args, timeout=60):
        self.commands.append(args)
        if "infra/scripts/backup.sh" in args:
            self.make_backup(self.written)
            return subprocess.CompletedProcess(args, self.returncode, f"backup written: backups/{self.written}\n", "")
        return subprocess.CompletedProcess(args, 0, "", "")

    def make_backup(self, name):
        folder = self.root / "backups" / name
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "manifest.json").write_text("{}")

    def test_notifies_only_when_state_changes(self):
        early = datetime(2026, 1, 1, 1)
        with patch.object(mac, "docker_ready", return_value=True), patch.object(mac, "notify") as notify, \
                patch.object(mac, "find_problems", side_effect=[["core 응답 없음"], ["core 응답 없음"], [], []]):
            for _ in range(4):
                mac.check(early)
        self.assertEqual([c.args[0] for c in notify.call_args_list], ["문제: core 응답 없음", "모든 서비스가 다시 정상입니다"])
        self.assertFalse(any("infra/scripts/backup.sh" in c for c in self.commands))  # 새벽 4시 전

    def test_backs_up_once_a_day_and_prunes_only_its_own(self):
        self.make_backup("manual")
        made = [f"auto-{i:02}" for i in range(mac.KEEP_BACKUPS)]
        for name in made:
            self.make_backup(name)
        state = {"backups": made}
        now = datetime(2026, 1, 2, 9)
        self.assertIsNone(mac.backup(state, now))
        self.assertIsNone(mac.backup(state, now))
        self.assertEqual(sum("infra/scripts/backup.sh" in c for c in self.commands), 1)
        left = {p.name for p in (self.root / "backups").iterdir()}
        self.assertEqual(left, {"manual", self.written, *made[1:]})

    def test_failed_backup_is_retried(self):
        self.returncode, state = 1, {}
        self.assertEqual(mac.backup(state, datetime(2026, 1, 2, 9)), "DB 백업 실패")
        self.assertNotIn("backup_date", state)

    def test_unverified_backup_does_not_remove_old_ones(self):
        self.make_backup("old")
        run = self.fake_run

        def broken(*args, timeout=60):
            done = run(*args)
            return subprocess.CompletedProcess(args, 1, "", "") if "--verify-only" in args else done

        with patch.object(mac, "run", broken):
            self.assertEqual(mac.backup({"backups": ["old"] * 20}, datetime(2026, 1, 2, 9)), "DB 백업 검증 실패")
        self.assertTrue((self.root / "backups" / "old").exists())


if __name__ == "__main__":
    unittest.main()
