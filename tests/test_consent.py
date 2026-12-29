import json
import time
import unittest
import urllib.error
import urllib.parse
from unittest import mock

from bot.config import SLACKBOT_AUTHKEYS
from bot.slack import api
from bot.storage.queue_db import PersistentQueue
from tests.test_requests import SECRET, BotTestCase, run, sign, slack_request
from tests.test_slack_api import Reply, http_error

RESPONSE_URL = "https://hooks.slack.com/commands/T1/2/private"


class InPersonJoinTest(BotTestCase):
    def submit(self, *replies, choice="yes", view_id="V1", metadata=None):
        """Submit the form; return (text shown in the popup, requests sent to Slack)."""
        payload = {"type": "view_submission", "user": {"id": "U1"}, "view": {
            "id": view_id, "callback_id": "inperson_consent",
            "private_metadata": json.dumps({"response_url": RESPONSE_URL}) if metadata is None else metadata,
            "state": {"values": {"group_consent": {"choice": {"selected_option": choice and {"value": choice}}}}},
        }}
        body = urllib.parse.urlencode({"payload": json.dumps(payload)})
        timestamp = str(int(time.time()))
        with mock.patch.object(api.urllib.request, "urlopen", side_effect=replies) as urlopen:
            code, out = run(json.dumps({"body": body, "timestamp": timestamp, "signature": sign(body, timestamp)}))
        self.assertEqual(code, 0)
        return out, [call.args[0] for call in urlopen.call_args_list]

    def test_form_remembers_where_the_command_was_used(self):
        SLACKBOT_AUTHKEYS.write_text(json.dumps({"SLACK_SIGNING_SECRET": SECRET, "SLACK_BOT_TOKEN": "x"}))
        with mock.patch("bot.slack.api.call") as call:
            run(slack_request("/passoff-inperson", trigger_id="1", response_url=RESPONSE_URL))
        view = json.loads(call.call_args.kwargs["view"])
        self.assertEqual(json.loads(view["private_metadata"]), {"response_url": RESPONSE_URL})

    def test_join_is_announced_in_the_channel(self):
        PersistentQueue().add_user_to_queue("U0", "online")
        out, requests = self.submit(Reply(b"ok"), choice="no")
        self.assertIn("You joined", out)
        self.assertNotIn("may not have been posted", out)
        self.assertEqual([request.full_url for request in requests], [RESPONSE_URL])
        message = json.loads(requests[0].data)
        self.assertEqual(message["response_type"], "in_channel")
        self.assertIn("<@U1> was added to the in-person passoff queue. There are 0 people", message["text"])
        self.assertIn("1 in front of them across both", message["text"])
        # The student's answer is only for them.
        self.assertNotRegex(message["text"].lower(), "group|individual")

    def test_nothing_is_announced_unless_the_student_joined(self):
        self.assertEqual(self.submit(choice=None)[1], [])
        self.submit(Reply(b"ok"))
        self.assertEqual(self.submit()[1], [])  # The same form again.
        self.assertEqual(self.submit(view_id="V2")[1], [])  # Already in the queue.

    def test_failed_announcement_keeps_the_student_in_the_queue(self):
        for reply in (http_error(404), TimeoutError("timed out")):
            with self.subTest(reply=reply):
                PersistentQueue().clear_queue()
                out, requests = self.submit(reply, view_id=str(reply))
                self.assertIn("You joined", out)
                self.assertIn("may not have been posted", out)
                self.assertEqual(len(requests), 1)
                self.assertEqual(PersistentQueue().get_users_in_queue(), ["U1"])
        self.assertIn("Could not announce in the channel that U1 joined", self.error_log())
        self.assertNotIn(RESPONSE_URL, self.error_log())

    def test_unsent_announcement_is_retried(self):
        out, requests = self.submit(urllib.error.URLError(ConnectionRefusedError()), Reply(b"ok"))
        self.assertEqual(len(requests), 2)
        self.assertNotIn("may not have been posted", out)

    def test_form_without_a_usable_address_still_joins(self):
        for i, metadata in enumerate(("", "junk", json.dumps({"response_url": "https://example.com/"}))):
            with self.subTest(metadata=metadata):
                PersistentQueue().clear_queue()
                out, requests = self.submit(view_id=f"V{i}", metadata=metadata)
                self.assertIn("You joined", out)
                self.assertEqual(requests, [])


if __name__ == "__main__":
    unittest.main()
