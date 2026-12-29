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

    def test_successful_delivery_has_no_warning(self):
        PersistentQueue().add_user_to_queue("U1", "online")
        reply, _ = self.call("/next")
        self.assertNotIn(":warning:", reply["text"])
        self.assertEqual(self.error_log(), "")

    def test_partial_failure_tells_the_ta_who_was_missed(self):
        for user in ("U1", "U2", "U3"):
            PersistentQueue().add_user_to_queue(user, "inperson", group_ok=True)

        def post(method, timeout, channel, text):
            if channel == "U1":
                raise SlackApiError("chat.postMessage: missing_scope", code="missing_scope", needed="chat:write")
            if channel == "U2":
                raise SlackApiError("chat.postMessage: no reply", network=True, outcome_unknown=True)

        reply, dms = self.call("/next-group", "3", side_effect=post)
        announcement, warning = reply["text"].split(":warning:")
        self.assertIn("<@U1>, <@U2>, <@U3>", announcement)
        self.assertIn("<@UTA1>, please make sure", warning)
        self.assertIn("couldn't DM <@U1>. The Slack app is missing the chat:write permission", warning)
        self.assertIn("couldn't confirm that my DM reached <@U2>", warning)
        self.assertNotIn("<@U3>", warning)
        self.assertEqual(len(dms), 3)
        self.assertIn("[slack_api] [/next-group by UTA1] Could not DM U1", self.error_log())
        self.assertIn("[network] [/next-group by UTA1] DM to U2 may not", self.error_log())
        self.assertEqual(PersistentQueue().get_users_in_queue(), [])

    def test_uncertain_dm_is_sent_only_once(self):
        with mock.patch("bot.slack.api.call",
                        side_effect=SlackApiError("late", network=True, outcome_unknown=True)) as api_call:
            self.assertEqual(notify.send_dms(["U1"], "hi").unconfirmed, ["U1"])
        self.assertEqual(api_call.call_count, 1)

    def test_dm_time_shrinks_when_the_request_started_late(self):
        with mock.patch("bot.slack.api.call") as api_call, \
                mock.patch.object(notify.deadline, "remaining", return_value=0.5):
            notify.send_dms(["U1"], "hi")
        self.assertLess(api_call.call_args.args[1], 0.5)

    def test_thread_limit_is_reported(self):
        with mock.patch.object(threading.Thread, "start", side_effect=RuntimeError("can't start new thread")):
            self.assertIn("U1", notify.send_dms(["U1"], "hi").failed)


if __name__ == "__main__":
    unittest.main()
