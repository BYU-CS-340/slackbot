import contextlib
import gc
import hashlib
import hmac
import io
import json
import time
import unittest
import urllib.parse
from unittest import mock

import slackbot
from bot.config import DB_PATH, ERROR_LOG_PATH, SLACKBOT_AUTHKEYS, TA_DICT_PATH
from bot.slack.api import SlackApiError
from bot.slack.signature import is_valid_signature
from bot.storage.errorlog import OLD_LOG_PATH, set_context
from bot.storage.queue_db import PersistentQueue

SECRET = "test-signing-secret"
TA = "UTA1"


def sign(body, timestamp, secret=SECRET):
    return "v0=" + hmac.new(secret.encode(), f"v0:{timestamp}:{body}".encode(), hashlib.sha256).hexdigest()


def slack_request(command, text="", user_id="USTUDENT", secret=SECRET, timestamp=None, **fields):
    body = urllib.parse.urlencode({"command": command, "text": text, "user_id": user_id, **fields})
    timestamp = str(int(time.time())) if timestamp is None else timestamp
    return json.dumps({"body": body, "timestamp": timestamp, "signature": sign(body, timestamp, secret)})


def run(raw_request):
    """Run a request; return (exit code, stdout)."""
    out = io.StringIO()
    code = 0
    with contextlib.redirect_stdout(out):
        try:
            slackbot.run(raw_request)
        except SystemExit as e:
            code = e.code or 0
    return code, out.getvalue()


class BotTestCase(unittest.TestCase):
    def setUp(self):
        gc.collect()  # Close leftover connections; Windows can't delete an open database.
        for path in (DB_PATH, ERROR_LOG_PATH, OLD_LOG_PATH):
            path.unlink(missing_ok=True)
        set_context("")
        SLACKBOT_AUTHKEYS.parent.mkdir(exist_ok=True)
        SLACKBOT_AUTHKEYS.write_text(json.dumps({"SLACK_SIGNING_SECRET": SECRET}))
        TA_DICT_PATH.write_text(json.dumps({TA: "alice"}))

    def error_log(self):
        return ERROR_LOG_PATH.read_text() if ERROR_LOG_PATH.exists() else ""


class SignatureTest(unittest.TestCase):
    def test_matches_slack_documentation_example(self):
        body = ("token=xyzz0WbapA4vBCDEFasx0q6G&team_id=T1DC2JH3J&team_domain=testteamnow"
                "&channel_id=G8PSS9T3V&channel_name=foobar&user_id=U2CERLKJA&user_name=roadrunner"
                "&command=%2Fwebhook-collect&text=&response_url=https%3A%2F%2Fhooks.slack.com"
                "%2Fcommands%2FT1DC2JH3J%2F397700885554%2F96rGlfmibIGlgcZRskXaIFfN"
                "&trigger_id=398738663015.47445629121.803a0bc887a14d10d2c447fce8b6703c")
        self.assertTrue(is_valid_signature(
            "8f742231b10e8888abcd99yyyzzz85a5", body, "1531420618",
            "v0=a2114d57b48eac39b9ad189dd8316235a7b4a8d21a10bd27519666489c69b503", now=1531420618))

    def test_rejects_stale_and_malformed(self):
        self.assertTrue(is_valid_signature(SECRET, "a=1", "1000", sign("a=1", "1000"), now=1300))
        self.assertFalse(is_valid_signature(SECRET, "a=1", "1000", sign("a=1", "1000"), now=1301))
        self.assertFalse(is_valid_signature(SECRET, "a=2", "1000", sign("a=1", "1000"), now=1000))
        self.assertFalse(is_valid_signature(SECRET, "a=1", "", "", now=1000))
        self.assertFalse(is_valid_signature("", "a=1", "1000", sign("a=1", "1000", ""), now=1000))
        self.assertFalse(is_valid_signature(SECRET, "a=1", "1000", "v0=\u00e9", now=1000))


class AuthenticationTest(BotTestCase):
    def test_signed_command_runs(self):
        code, out = run(slack_request("/passoff-online"))
        self.assertEqual(code, 0)
        self.assertIn("You were added", json.loads(out)["text"])

    def test_forged_ta_command_is_rejected(self):
        PersistentQueue().add_user_to_queue("USTUDENT", "online")
        for raw in (slack_request("/next", user_id=TA, secret="wrong"),
                    slack_request("/next", user_id=TA, timestamp="1000"),
                    json.dumps({"body": "command=/next&text=&user_id=UTA1", "timestamp": "", "signature": ""}),
                    "", "[]", "false"):
            with self.subTest(raw=raw):
                self.assertEqual(run(raw), (slackbot.EXIT_UNAUTHORIZED, ""))
        self.assertEqual(PersistentQueue().get_users_in_queue(), ["USTUDENT"])

    def test_missing_secret_rejects_and_logs(self):
        SLACKBOT_AUTHKEYS.write_text("{}")
        self.assertEqual(run(slack_request("/queue")), (slackbot.EXIT_UNAUTHORIZED, ""))
        self.assertIn("SLACK_SIGNING_SECRET is not set", self.error_log())


class ErrorLoggingTest(BotTestCase):
    def test_command_crash_is_logged_and_reported_as_json(self):
        with mock.patch("bot.handlers.student.PersistentQueue", side_effect=RuntimeError("disk on fire")):
            code, out = run(slack_request("/queue"))
        self.assertEqual(code, 0)
        self.assertIn("Something went wrong", json.loads(out)["text"])
        self.assertNotIn("disk on fire", out)
        self.assertIn("Command /queue failed", self.error_log())
        self.assertIn("disk on fire", self.error_log())

    def test_modal_failure_reason_is_logged(self):
        SLACKBOT_AUTHKEYS.write_text(json.dumps({"SLACK_SIGNING_SECRET": SECRET, "SLACK_BOT_TOKEN": "x"}))
        with mock.patch("bot.slack.api.call", side_effect=SlackApiError("views.open: invalid_auth")):
            _, out = run(slack_request("/passoff-inperson", trigger_id="1"))
        self.assertIn("You have not joined", json.loads(out)["text"])
        self.assertIn("views.open: invalid_auth", self.error_log())


if __name__ == "__main__":
    unittest.main()
