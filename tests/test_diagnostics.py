import json
import os
import re
import sqlite3
import subprocess
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

import slackbot
from bot import checks, config, deadline
from bot.slack.api import REQUIRED_SCOPES, SlackApiError
from bot.config import DB_PATH, ERROR_LOG_PATH, REPO_ROOT, SLACKBOT_AUTHKEYS, TA_DICT_PATH
from bot.storage import errorlog
from bot.storage.ta_db import TaList
from tests.test_requests import SECRET, TA, BotTestCase, run, slack_request


class LogTest(BotTestCase):
    def test_entry_has_time_zone_category_and_command(self):
        errorlog.set_context("/next", "UTA1")
        errorlog.log("oops", "database")
        self.assertRegex(self.error_log(),
                         r"^\[\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d[+-]\d\d:\d\d\] \[database\] \[/next by UTA1\] oops\n$")

    def test_secrets_are_redacted(self):
        errorlog.log("xoxb-12-abc 'Bearer xyz' https://hooks.slack.com/commands/T1/2/abc")
        self.assertEqual(self.error_log().count("[redacted]"), 3)
        self.assertIsNone(re.search("abc|xyz", self.error_log()))

    def test_log_size_is_limited(self):
        with mock.patch.object(errorlog, "MAX_LOG_BYTES", 1000):
            for i in range(100):
                errorlog.log(f"entry {i} " + "x" * 80)
        logs = errorlog.read_logs().decode()
        self.assertLess(len(logs), 2500)
        self.assertIn("entry 99 ", logs)
        self.assertNotIn("entry 5 ", logs)
        self.assertGreater(errorlog.clear_logs(), 0)
        self.assertEqual(errorlog.read_logs(), b"")

    def test_errorlog_command_survives_unreadable_log(self):
        with mock.patch("bot.handlers.errorlog.read_logs", side_effect=PermissionError(13, "Permission denied")):
            _, out = run(slack_request("/errorlog", user_id=TA))
        self.assertIn("Couldn't read error.log (Permission denied)", json.loads(out)["text"])

    def test_errorlog_command_works_without_a_bot_token(self):
        errorlog.log("the logged failure")
        _, out = run(slack_request("/errorlog", user_id=TA))
        self.assertIn("the logged failure", json.loads(out)["text"])


class DeadlineTest(unittest.TestCase):
    def tearDown(self):
        deadline.start()

    def test_startup_time_counts(self):
        deadline.start(time.time() - 1)
        self.assertAlmostEqual(deadline.remaining(), deadline.BUDGET_SECONDS - 1, delta=0.2)
        deadline.start(time.time() - 100)
        self.assertEqual(deadline.remaining(), 0)

    def test_missing_or_future_time_is_ignored(self):
        for received_at in (None, "junk", time.time() + 100):
            deadline.start(received_at)
            self.assertAlmostEqual(deadline.remaining(), deadline.BUDGET_SECONDS, delta=0.2)


class WebRootTest(BotTestCase):
    def test_refuses_to_run_inside_public_html(self):
        inside = Path(config.PRIVATE_DIR) / "public_html" / "slack"
        with mock.patch.object(slackbot, "PRIVATE_DIR", inside), mock.patch("sys.stderr") as stderr:
            self.assertEqual(run(slack_request("/queue")), (slackbot.EXIT_UNSAFE_CONFIG, ""))
        self.assertIn("Refusing to run", str(stderr.write.call_args_list))
        self.assertFalse(inside.exists())

    def test_other_locations_are_allowed(self):
        self.assertIsNone(config.private_dir_problem(Path("/users/groups/cs340ta/slackbot-private")))
        self.assertIsNotNone(config.private_dir_problem(Path("/users/groups/cs340ta/public_html/private")))


class PreflightTest(BotTestCase):
    def setUp(self):
        super().setUp()
        SLACKBOT_AUTHKEYS.write_text(json.dumps({"SLACK_SIGNING_SECRET": SECRET, "SLACK_BOT_TOKEN": "xoxb-hidden"}))

    def failures(self):
        return [check.name for check in checks.run_checks() if check.status == checks.FAIL]

    def test_healthy_setup_passes_without_showing_secrets(self):
        TaList()
        self.assertEqual(self.failures(), [])
        output = "\n".join(map(str, checks.run_checks()))
        self.assertNotIn("xoxb-hidden", output)
        self.assertNotIn(SECRET, output)

    def test_command_line_reports_legacy_schema_without_changing_it(self):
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

    def test_missing_database_is_not_created(self):
        checks.run_checks()
        self.assertFalse(DB_PATH.exists())

    def test_problems_are_reported(self):
        DB_PATH.write_bytes(b"not a database" * 100)
        SLACKBOT_AUTHKEYS.write_text(json.dumps({"SLACK_BOT_TOKEN": "xoxb-1"}))
        self.assertEqual(self.failures(), ["Secrets file", "Database"])
        DB_PATH.unlink()
        TA_DICT_PATH.write_text("{")
        self.assertIn("TA list", self.failures())

    def test_slack_scopes(self):
        with mock.patch("bot.slack.api.granted_scopes", return_value=set(REQUIRED_SCOPES)):
            self.assertEqual(checks.check_slack()[0].status, checks.OK)
        with mock.patch("bot.slack.api.granted_scopes", return_value=set(REQUIRED_SCOPES) - {"chat:write"}):
            self.assertIn("missing chat:write", checks.check_slack()[0].detail)
        with mock.patch("bot.slack.api.granted_scopes", side_effect=SlackApiError("auth.test: invalid_auth", code="invalid_auth")):
            self.assertIn("bot token", checks.check_slack()[0].detail)

    def test_bottest_includes_web_server_checks(self):
        _, out = run(slack_request("/bottest", "a b", user_id=TA))
        text = json.loads(out)["text"]
        self.assertIn("args: ['a', 'b']", text)
        self.assertIn("[OK] Schema: up to date", text)

    @unittest.skipUnless(os.name == "posix", "needs POSIX permissions")
    def test_world_readable_secrets_are_flagged(self):
        SLACKBOT_AUTHKEYS.chmod(0o644)
        self.assertIn("open to every user", "\n".join(map(str, checks.check_secrets())))


if __name__ == "__main__":
    unittest.main()
