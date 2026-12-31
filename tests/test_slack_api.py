"""How calls to Slack handle errors. The main rule: never send something twice."""

import ssl
import unittest
import urllib.error
from unittest import mock

from bot.config import ConfigError
from bot.slack import api
from bot.slack.api import SlackApiError
from tests.helpers import TOKEN, BotTestCase, Reply, http_error, slack_replies


class SlackApiTest(BotTestCase):
    def setUp(self):
        super().setUp()
        self.set_token(TOKEN)
        patcher = mock.patch.object(api.time, "sleep")
        self.sleep = patcher.start()
        self.addCleanup(patcher.stop)

    def expect_failure(self, *replies):
        """Every reply must be used, so this also checks the number of attempts."""
        with slack_replies(*replies) as urlopen, self.assertRaises(SlackApiError) as caught:
            api.call("chat.postMessage", channel="U1", text="hi")
        self.assertEqual(urlopen.call_count, len(replies))
        self.assertNotIn(TOKEN, str(caught.exception))
        return caught.exception

    def test_setup_errors_explain_the_fix(self):
        for reply in (Reply({"ok": False, "error": "missing_scope", "needed": "chat:write", "provided": "commands"}),
                      Reply({"ok": False, "error": "missing_scope"},
                            X_Accepted_OAuth_Scopes="chat:write", X_OAuth_Scopes="commands")):
            error = self.expect_failure(reply)
            self.assertIn("needed: chat:write; granted: commands", str(error))
            self.assertRegex(error.advice, "chat:write.*reinstall")
        self.assertIn("bot token", self.expect_failure(Reply({"ok": False, "error": "token_revoked"})).advice)

    def test_rate_limit_is_retried_only_if_there_is_time(self):
        for limited in (http_error(429, Retry_After="1"),
                        Reply({"ok": False, "error": "ratelimited"}, Retry_After="1")):
            with slack_replies(limited, Reply({"ok": True})):
                self.assertEqual(api.call("chat.postMessage"), {"ok": True})
            self.sleep.assert_called_with(1.0)
        self.assertIn("30 seconds", self.expect_failure(http_error(429, Retry_After="30")).advice)

    def test_failed_connection_is_retried_once(self):
        refused = urllib.error.URLError(ConnectionRefusedError("refused"))
        with slack_replies(refused, Reply({"ok": True})):
            self.assertEqual(api.call("chat.postMessage"), {"ok": True})
        self.assertFalse(self.expect_failure(refused, refused).outcome_unknown)
        self.expect_failure(urllib.error.URLError(ssl.SSLCertVerificationError("bad certificate")))

    def test_uncertain_outcomes_are_never_retried(self):
        for reply in (TimeoutError("timed out"), ConnectionResetError("reset"), http_error(503),
                      Reply(b"<html>"), Reply(b"[]"), Reply({"ok": False, "error": "internal_error"})):
            with self.subTest(reply=reply):
                self.assertTrue(self.expect_failure(reply).outcome_unknown)

    def test_malformed_token_is_not_echoed(self):
        self.set_token(TOKEN + "\n")
        with slack_replies() as urlopen, self.assertRaises(ConfigError) as caught:
            api.call("auth.test")
        urlopen.assert_not_called()
        self.assertNotIn(TOKEN, str(caught.exception))


if __name__ == "__main__":
    unittest.main()
