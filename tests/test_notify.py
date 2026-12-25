import json
import threading
import time
import unittest
from unittest import mock

from bot.slack import notify
from bot.slack.api import SlackApiError
from bot.storage.queue_db import PersistentQueue
from tests.test_requests import TA, BotTestCase, run, slack_request


class CalledStudentDmTest(BotTestCase):
    def call(self, command, text="", **api_behavior):
        """Run a TA command; return (channel reply, {user: DM text})."""
        with mock.patch("bot.slack.api.call", **api_behavior) as api_call:
            code, out = run(slack_request(command, text, user_id=TA))
        self.assertEqual(code, 0)
        dms = {}
        for args in api_call.call_args_list:
            self.assertEqual(args.args[0], "chat.postMessage")
            dms[args.kwargs["channel"]] = args.kwargs["text"]
        return json.loads(out), dms

    def test_each_next_command_dms_the_called_student(self):
        for command, queue_type, expected in (
            ("/next", "online", "Please DM <@UTA1> the link"),
            ("/next-online", "online", "Please DM <@UTA1> the link"),
            ("/next-inperson", "inperson", "Please come in"),
        ):
            with self.subTest(command=command):
                PersistentQueue().add_user_to_queue("U1", queue_type)
                reply, dms = self.call(command)
                self.assertIn("<@U1>", reply["text"])
                self.assertEqual(list(dms), ["U1"])
                self.assertIn(expected, dms["U1"])

    def test_group_dms_everyone_called(self):
        for user in ("U1", "U2", "U3"):
            PersistentQueue().add_user_to_queue(user, "inperson", group_ok=True)
        _, dms = self.call("/next-group", "2")
        self.assertEqual(set(dms), {"U1", "U2"})

    def test_empty_queue_sends_no_dm(self):
        self.assertEqual(self.call("/next")[1], {})

    def test_failed_dm_still_announces_and_is_logged(self):
        PersistentQueue().add_user_to_queue("U1", "online")
        reply, _ = self.call("/next", side_effect=SlackApiError("chat.postMessage: missing_scope"))
        self.assertEqual(reply["response_type"], "in_channel")
        self.assertIn("<@U1>", reply["text"])
        self.assertIn("Could not DM U1: SlackApiError: chat.postMessage: missing_scope", self.error_log())

    def test_slow_slack_does_not_delay_the_reply(self):
        for user in ("U1", "U2", "U3"):
            PersistentQueue().add_user_to_queue(user, "inperson", group_ok=True)
        release = threading.Event()
        self.addCleanup(release.set)
        start = time.monotonic()
        with mock.patch.object(notify, "DM_DEADLINE_SECONDS", 0.1):
            reply, _ = self.call("/next-group", "3", side_effect=lambda *a, **k: release.wait(10))
        self.assertLess(time.monotonic() - start, 2)
        self.assertIn("<@U3>", reply["text"])
        self.assertIn("DM to U3 may not have been sent", self.error_log())


if __name__ == "__main__":
    unittest.main()
