import contextlib
import io
import json
import unittest
from unittest import mock

from bot.config import ERROR_LOG_PATH
from bot.slack import api
from bot.storage.errorlog import log
from tests.test_requests import SECRET, SLACKBOT_AUTHKEYS, TA, BotTestCase, run, slack_request

REPLY = {"ok": True, "channel": {"id": "D1"}, "upload_url": "https://files.example/x", "file_id": "F1"}


class ErrorLogTest(BotTestCase):
    def setUp(self):
        super().setUp()
        SLACKBOT_AUTHKEYS.write_text(json.dumps({"SLACK_SIGNING_SECRET": SECRET, "SLACK_BOT_TOKEN": "x"}))
        self.clock = 0.0
        self.timeouts = []
        log("the logged failure")

    def errorlog(self, seconds_per_call):
        def urlopen(request, timeout):
            self.timeouts.append(timeout)
            self.clock += min(seconds_per_call, timeout)
            if seconds_per_call > timeout:
                raise TimeoutError("timed out")
            return contextlib.nullcontext(io.BytesIO(json.dumps(REPLY).encode()))

        with mock.patch.object(api.urllib.request, "urlopen", urlopen), \
                mock.patch.object(api.time, "monotonic", lambda: self.clock):
            _, out = run(slack_request("/errorlog", user_id=TA))
        return json.loads(out)["text"]

    def test_sends_file(self):
        self.assertIn(f"Sent {ERROR_LOG_PATH.name}", self.errorlog(0.25))
        self.assertEqual(self.timeouts, [2.0, 1.75, 1.5, 1.25])

    def test_slow_slack_falls_back_to_tail_within_deadline(self):
        for seconds in (0.75, 1.0, 5.0):
            with self.subTest(seconds=seconds):
                self.clock = 0.0
                self.assertIn("the logged failure", self.errorlog(seconds))
                self.assertLessEqual(self.clock, api.TIMEOUT_SECONDS)


if __name__ == "__main__":
    unittest.main()
