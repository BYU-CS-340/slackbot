import contextlib
import email.message
import io
import json
import ssl
import unittest
import urllib.error
from unittest import mock

from bot.config import ConfigError, SLACKBOT_AUTHKEYS
from bot.slack import api
from bot.slack.api import SlackApiError
from tests.test_requests import SECRET, BotTestCase

TOKEN = "xoxb-1234-secret"


class Reply(io.BytesIO):
    def __init__(self, body, **headers):
        super().__init__(json.dumps(body).encode() if isinstance(body, dict) else body)
        self.headers = email.message.Message()
        for name, value in headers.items():
            self.headers[name.replace("_", "-")] = value


def http_error(code, **headers):
    return urllib.error.HTTPError("https://slack.com/api/x", code, "error", Reply({}, **headers).headers, io.BytesIO())


class SlackApiTest(BotTestCase):
    def setUp(self):
        super().setUp()
        SLACKBOT_AUTHKEYS.write_text(json.dumps({"SLACK_SIGNING_SECRET": SECRET, "SLACK_BOT_TOKEN": TOKEN}))

    @contextlib.contextmanager
    def slack(self, *replies):
        with mock.patch.object(api.urllib.request, "urlopen", side_effect=replies) as urlopen, \
                mock.patch.object(api.time, "sleep") as sleep:
            self.sleep = sleep
            yield urlopen

    def expect_failure(self, *replies, attempts=1):
        with self.slack(*replies) as urlopen, self.assertRaises(SlackApiError) as caught:
            api.call("chat.postMessage", channel="U1", text="hi")
        self.assertEqual(urlopen.call_count, attempts)
        self.assertNotIn(TOKEN, str(caught.exception))
        return caught.exception

    def test_missing_scope_names_needed_and_granted_scopes(self):
        error = self.expect_failure(Reply({"ok": False, "error": "missing_scope", "needed": "chat:write",
                                 "provided": "commands,im:write"}))
        self.assertIn("needed: chat:write; granted: commands,im:write", str(error))
        self.assertIn("chat:write", error.advice)
        self.assertIn("reinstall", error.advice)

    def test_missing_scope_falls_back_to_headers(self):
        error = self.expect_failure(Reply({"ok": False, "error": "missing_scope"},
                                X_Accepted_OAuth_Scopes="chat:write", X_OAuth_Scopes="commands"))
        self.assertIn("needed: chat:write; granted: commands", str(error))

    def test_bad_tokens_are_not_retried(self):
        for code in ("invalid_auth", "token_revoked", "account_inactive"):
            with self.subTest(code=code):
                self.assertIn("bot token", self.expect_failure(Reply({"ok": False, "error": code})).advice)

    def test_waits_for_retry_after_when_there_is_time(self):
        for limited in (http_error(429, Retry_After="1"),
                        Reply({"ok": False, "error": "ratelimited"}, Retry_After="1")):
            with self.slack(limited, Reply({"ok": True})):
                self.assertEqual(api.call("chat.postMessage"), {"ok": True})
            self.sleep.assert_called_once_with(1.0)

    def test_does_not_retry_before_retry_after(self):
        self.assertIn("30 seconds", self.expect_failure(http_error(429, Retry_After="30")).advice)
        self.assertFalse(self.expect_failure(http_error(429)).outcome_unknown)

    def test_failed_connection_is_retried_once(self):
        refused = urllib.error.URLError(ConnectionRefusedError("refused"))
        with self.slack(refused, Reply({"ok": True})) as urlopen:
            api.call("chat.postMessage")
        self.assertEqual(urlopen.call_count, 2)
        error = self.expect_failure(refused, refused, attempts=2)
        self.assertTrue(error.network)
        self.assertFalse(error.outcome_unknown)

    def test_uncertain_outcomes_are_never_retried(self):
        for reply in (TimeoutError("timed out"), ConnectionResetError("reset"), http_error(503),
                      Reply(b"<html>"), Reply(b"[]"), Reply({"ok": False, "error": "internal_error"})):
            with self.subTest(reply=reply):
                self.assertTrue(self.expect_failure(reply).outcome_unknown)

    def test_certificate_errors_are_not_retried(self):
        self.expect_failure(urllib.error.URLError(ssl.SSLCertVerificationError("bad certificate")))

    def test_malformed_token_is_not_echoed(self):
        SLACKBOT_AUTHKEYS.write_text(json.dumps({"SLACK_BOT_TOKEN": TOKEN + "\n"}))
        with self.slack() as urlopen, self.assertRaises(ConfigError) as caught:
            api.call("auth.test")
        urlopen.assert_not_called()
        self.assertNotIn(TOKEN, str(caught.exception))

    def test_granted_scopes(self):
        with self.slack(Reply({"ok": True}, X_OAuth_Scopes="commands, chat:write")):
            self.assertEqual(api.granted_scopes(), {"commands", "chat:write"})


if __name__ == "__main__":
    unittest.main()
