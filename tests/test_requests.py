"""Which requests the bot accepts, and what happens when one crashes."""

import json
import unittest
from pathlib import Path
from unittest import mock

import slackbot
from bot import config
from bot.config import SLACKBOT_AUTHKEYS
from bot.slack.signature import is_valid_signature
from tests.helpers import SECRET, TA, BotTestCase, command_request, run, sign


class RequestTest(BotTestCase):
    def test_signature_matches_slack_documentation_example(self):
        body = ("token=xyzz0WbapA4vBCDEFasx0q6G&team_id=T1DC2JH3J&team_domain=testteamnow"
                "&channel_id=G8PSS9T3V&channel_name=foobar&user_id=U2CERLKJA&user_name=roadrunner"
                "&command=%2Fwebhook-collect&text=&response_url=https%3A%2F%2Fhooks.slack.com"
                "%2Fcommands%2FT1DC2JH3J%2F397700885554%2F96rGlfmibIGlgcZRskXaIFfN"
                "&trigger_id=398738663015.47445629121.803a0bc887a14d10d2c447fce8b6703c")
        self.assertTrue(is_valid_signature(
            "8f742231b10e8888abcd99yyyzzz85a5", body, "1531420618",
            "v0=a2114d57b48eac39b9ad189dd8316235a7b4a8d21a10bd27519666489c69b503", now=1531420618))

    def test_stale_and_malformed_signatures_are_invalid(self):
        self.assertTrue(is_valid_signature(SECRET, "a=1", "1000", sign("a=1", "1000"), now=1300))
        self.assertFalse(is_valid_signature(SECRET, "a=1", "1000", sign("a=1", "1000"), now=1301))
        self.assertFalse(is_valid_signature(SECRET, "a=2", "1000", sign("a=1", "1000"), now=1000))
        self.assertFalse(is_valid_signature(SECRET, "a=1", "", "", now=1000))
        self.assertFalse(is_valid_signature("", "a=1", "1000", sign("a=1", "1000", ""), now=1000))
        self.assertFalse(is_valid_signature(SECRET, "a=1", "1000", "v0=\u00e9", now=1000))

    def test_forged_ta_command_is_rejected(self):
        self.join("U1")
        for raw in (command_request("/next", TA, secret="wrong"),
                    command_request("/next", TA, timestamp="1000"),
                    json.dumps({"body": "command=/next&text=&user_id=UTA1", "timestamp": "", "signature": ""}),
                    "", "[]", "false"):
            with self.subTest(raw=raw):
                self.assertEqual(run(raw), (slackbot.EXIT_UNAUTHORIZED, ""))
        self.assert_queue("U1")

    def test_missing_secret_rejects_and_logs(self):
        SLACKBOT_AUTHKEYS.write_text("{}")
        self.assertEqual(run(command_request("/queue")), (slackbot.EXIT_UNAUTHORIZED, ""))
        self.assertIn("SLACK_SIGNING_SECRET is not set", self.error_log())

    def test_refuses_to_run_inside_public_html(self):
        inside = Path(config.PRIVATE_DIR) / "public_html" / "slack"
        with mock.patch.object(slackbot, "PRIVATE_DIR", inside), mock.patch("sys.stderr") as stderr:
            self.assertEqual(run(command_request("/queue")), (slackbot.EXIT_UNSAFE_CONFIG, ""))
        self.assertIn("Refusing to run", str(stderr.write.call_args_list))
        self.assertFalse(inside.exists())

    def test_crash_is_logged_but_not_shown(self):
        with mock.patch("bot.handlers.student.PersistentQueue", side_effect=RuntimeError("disk on fire")):
            text = self.command("/queue")
        self.assertIn("Something went wrong", text)
        self.assertNotIn("disk on fire", text)
        self.assertRegex(self.error_log(), r"^\[\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d[+-]\d\d:\d\d\] \[internal\] "
                                           r"\[/queue by U1\] Command /queue failed")
        self.assertIn("disk on fire", self.error_log())


if __name__ == "__main__":
    unittest.main()
