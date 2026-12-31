"""Finding the private folder, and the checks in preflight.py."""

import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from bot import checks, config
from bot.config import DB_PATH, ERROR_LOG_PATH, REPO_ROOT, SLACKBOT_AUTHKEYS, TA_DICT_PATH
from bot.storage.ta_db import TaList
from tests.helpers import SECRET, TOKEN, BotTestCase


class PrivateFolderTest(unittest.TestCase):
    def test_order_of_preference(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "public_html" / "slack"
            private = Path(tmp) / "slackbot-private"
            with mock.patch.object(config, "REPO_ROOT", repo), mock.patch.dict(os.environ):
                del os.environ["SLACKBOT_PRIVATE_DIR"]
                self.assertEqual(config.find_private_dir(), repo)
                private.mkdir()
                self.assertEqual(config.find_private_dir(), private)
                os.environ["SLACKBOT_PRIVATE_DIR"] = "/elsewhere"
                self.assertEqual(config.find_private_dir(), Path("/elsewhere"))


class PreflightTest(BotTestCase):
    def setUp(self):
        super().setUp()
        self.set_token(TOKEN)

    def failures(self):
        return [check.name for check in checks.run_checks() if check.status == checks.FAIL]

    def test_healthy_setup_passes_without_showing_secrets(self):
        TaList()
        self.assertEqual(self.failures(), [])
        output = "\n".join(map(str, checks.run_checks()))
        self.assertNotIn(TOKEN, output)
        self.assertNotIn(SECRET, output)

    def test_problems_are_reported(self):
        DB_PATH.write_bytes(b"not a database" * 100)
        SLACKBOT_AUTHKEYS.write_text(json.dumps({"SLACK_BOT_TOKEN": TOKEN}))
        self.assertEqual(self.failures(), ["Secrets file", "Database"])
        DB_PATH.unlink()
        TA_DICT_PATH.write_text("{")
        self.assertIn("TA list", self.failures())
        self.assertFalse(DB_PATH.exists())

    def test_command_line_reports_a_pending_upgrade_without_doing_it(self):
        conn = sqlite3.connect(DB_PATH)
        conn.execute("CREATE TABLE tas (user TEXT NOT NULL)")
        conn.close()
        before = DB_PATH.read_bytes()
        result = subprocess.run([sys.executable, "preflight.py"], cwd=REPO_ROOT, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("archive the old tas table", result.stdout)
        self.assertIn("1 will be imported", result.stdout)
        self.assertEqual(DB_PATH.read_bytes(), before)
        self.assertFalse(ERROR_LOG_PATH.exists())


if __name__ == "__main__":
    unittest.main()
