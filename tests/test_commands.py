"""What each slash command does, from Slack's request to the bot's reply."""

import json
import re
import time
import unittest
from unittest import mock

from bot.config import ERROR_LOG_PATH, TA_DICT_PATH
from bot.router import TA_ONLY_HANDLERS
from bot.slack import api
from bot.slack.api import REQUIRED_SCOPES, SlackApiError
from bot.storage.errorlog import log
from bot.storage.queue_db import PersistentQueue
from tests.helpers import (RESPONSE_URL, TA, TOKEN, BotTestCase, Reply, command_request, http_error, run,
                           signed_request, slack_replies)


class StudentCommandTest(BotTestCase):
    def test_join_wait_and_leave(self):
        self.join("U0", queue_type="inperson")
        self.assertIn("/passoff-online or /passoff-inperson", self.command("/passoff"))
        reply = json.loads(run(command_request("/passoff-online"))[1])
        self.assertEqual(reply["response_type"], "in_channel")
        self.assertIn("0 people in front of you in that queue, and 1 in front of you across both", reply["text"])
        self.assertIn("already in a passoff queue", self.command("/passoff-online"))
        self.assertIn("already in a passoff queue", self.command("/passoff-inperson"))
        self.assertIn("online queue, with 0 people ahead in that queue and 1 ahead across both", self.command("/wait"))
        self.assertIn("Successfully removed you", self.command("/nevermind"))
        self.assertIn("Couldn't remove you", self.command("/nevermind"))
        self.assert_queue("U0")

    def test_students_cannot_use_ta_commands(self):
        self.join("U0")
        for command in [f"/{name}" for name in TA_ONLY_HANDLERS] + ["/nevermind <@U0>", "/ta add <@U1>"]:
            with self.subTest(command=command):
                self.assertIn("TA command only", self.command(command))
        self.assert_queue("U0")


class InPersonFormTest(BotTestCase):
    def submit(self, *replies, choice="yes", view_id="V1", metadata=json.dumps({"response_url": RESPONSE_URL})):
        """Submit the form; return (text shown in the popup, requests sent to Slack)."""
        payload = {"type": "view_submission", "user": {"id": "U1"}, "view": {
            "id": view_id, "callback_id": "inperson_consent", "private_metadata": metadata,
            "state": {"values": {"group_consent": {"choice": {"selected_option": choice and {"value": choice}}}}},
        }}
        with slack_replies(*replies) as urlopen:
            code, out = run(signed_request({"payload": json.dumps(payload)}))
        self.assertEqual(code, 0)
        return out, [call.args[0] for call in urlopen.call_args_list]

    def test_command_opens_the_form_without_joining(self):
        self.set_token(TOKEN)
        with mock.patch("bot.slack.api.call") as call:
            run(command_request("/passoff-inperson", trigger_id="1", response_url=RESPONSE_URL))
        view = json.loads(call.call_args.kwargs["view"])
        self.assertEqual(json.loads(view["private_metadata"]), {"response_url": RESPONSE_URL})
        with mock.patch("bot.slack.api.call", side_effect=SlackApiError("views.open: invalid_auth")):
            self.assertIn("You have not joined", self.command("/passoff-inperson", trigger_id="1"))
        self.assertIn("views.open: invalid_auth", self.error_log())
        self.assert_queue()

    def test_join_is_announced_without_the_students_answer(self):
        self.join("U0")
        out, requests = self.submit(Reply(b"ok"), choice="no")
        self.assertIn("Individual passoff only", out)
        self.assertNotIn("may not have been posted", out)
        self.assertEqual([request.full_url for request in requests], [RESPONSE_URL])
        message = json.loads(requests[0].data)
        self.assertEqual(message["response_type"], "in_channel")
        self.assertIn("<@U1> was added to the in-person passoff queue. There are 0 people", message["text"])
        self.assertIn("1 in front of them across both", message["text"])
        self.assertNotRegex(message["text"].lower(), "group|individual")

    def test_nothing_is_announced_unless_the_student_joined(self):
        self.assertEqual(self.submit(choice=None)[1], [])
        self.assert_queue()
        self.submit(Reply(b"ok"))
        self.assertEqual(self.submit(view_id="V2")[1], [])  # Already in the queue.
        self.assert_queue("U1")
        self.command("/nevermind")
        self.assertEqual(self.submit()[1], [])  # Slack resent the first form, which must not rejoin them.
        self.assert_queue()

    def test_failed_announcement_keeps_the_student_in_the_queue(self):
        for i, (replies, metadata) in enumerate((
            ([http_error(404)], json.dumps({"response_url": RESPONSE_URL})),
            ([TimeoutError("timed out")], json.dumps({"response_url": RESPONSE_URL})),
            ([], "junk"),
            ([], json.dumps({"response_url": "https://example.com/"})),
        )):
            with self.subTest(replies=replies, metadata=metadata):
                PersistentQueue().clear_queue()
                out, requests = self.submit(*replies, view_id=f"V{i}", metadata=metadata)
                self.assertIn("You joined", out)
                self.assertIn("may not have been posted", out)
                self.assertEqual(len(requests), len(replies))
                self.assert_queue("U1")
        self.assertIn("Could not announce in the channel that U1 joined", self.error_log())


class NextTest(BotTestCase):
    def call(self, command, **api_behavior):
        """Run a TA command; return (channel reply, {user: DM text})."""
        with mock.patch("bot.slack.api.call", **api_behavior) as api_call:
            text = self.command(command, TA)
        return text, {args.kwargs["channel"]: args.kwargs["text"] for args in api_call.call_args_list}

    def test_each_command_calls_and_dms_the_right_student(self):
        self.join("U1", "U2", queue_type="inperson")
        self.join("U3", "U4")
        for command, user, instruction in (("/next-online", "U3", "Please DM <@UTA1> the link"),
                                           ("/next", "U1", "Please come in"),
                                           ("/next-inperson", "U2", "Please come in"),
                                           ("/next", "U4", "Please DM <@UTA1> the link")):
            with self.subTest(command=command, user=user):
                text, dms = self.call(command)
                self.assertIn(f"You are up <@{user}>. {instruction}", text)
                self.assertNotIn(":warning:", text)
                self.assertEqual(list(dms), [user])
                self.assertIn(instruction, dms[user])
        self.assertEqual(self.call("/next"), ("Hmm, no one is in either queue, so nothing was done.", {}))

    def test_group_never_skips_an_individual_passoff(self):
        self.join("U1", "U2", "U3", queue_type="inperson", group_ok=True)
        self.join("U4", queue_type="inperson")
        self.join("U5", queue_type="inperson", group_ok=True)
        for size in ("", " 0", " 6", " 1.5", " two"):
            self.assertIn("Usage", self.call("/next-group" + size)[0])
        text, dms = self.call("/next-group 2")
        self.assertIn("<@U1>, <@U2>", text)
        self.assertEqual(set(dms), {"U1", "U2"})
        self.assertEqual(set(self.call("/next-group 5")[1]), {"U3"})
        self.assertIn("needs an individual passoff", self.call("/next-group 5")[0])
        self.assert_queue("U4", "U5")

    def test_failed_dms_are_logged_and_tell_the_ta_who_was_missed(self):
        self.join("U1", "U2", "U3", queue_type="inperson", group_ok=True)

        def post(method, timeout, channel, text):
            if channel == "U1":
                raise SlackApiError("chat.postMessage: missing_scope", code="missing_scope", needed="chat:write")
            if channel == "U2":
                raise SlackApiError("chat.postMessage: no reply", network=True, outcome_unknown=True)

        text, _ = self.call("/next-group 3", side_effect=post)
        announcement, warning = text.split(":warning:")
        self.assertIn("<@U1>, <@U2>, <@U3>", announcement)
        self.assertIn("<@UTA1>, please make sure", warning)
        self.assertIn("couldn't DM <@U1>. The Slack app is missing the chat:write permission", warning)
        self.assertIn("couldn't confirm that my DM reached <@U2>", warning)
        self.assertNotIn("<@U3>", warning)
        self.assertIn("[slack_api] [/next-group by UTA1] Could not DM U1", self.error_log())
        self.assertIn("[network] [/next-group by UTA1] DM to U2 may not", self.error_log())
        self.assert_queue()

    def test_slow_slack_does_not_make_a_late_reply_later(self):
        self.join("U1")
        start = time.monotonic()
        with mock.patch("bot.slack.api.call", side_effect=lambda *a, **k: time.sleep(1.5)):
            # The web server got this 2.3 seconds ago, so little of the 2.5-second budget is left.
            text = self.command("/next", TA, received_at=time.time() - 2.3)
        self.assertLess(time.monotonic() - start, 1)
        self.assertIn("couldn't confirm that my DM reached <@U1>", text)


class TaCommandTest(BotTestCase):
    def test_queue_close_and_clear_list_everyone_with_join_times(self):
        for command in ("/queue", "/closequeue", "/clearqueue"):
            with self.subTest(command=command):
                PersistentQueue().clear_queue()
                with mock.patch("bot.storage.queue_db.time.time", return_value=1766500000.9):
                    self.join("U1")
                    self.join("U2", queue_type="inperson")
                text = self.command(command, TA)
                for user in ("U1", "U2"):
                    self.assertIn(f"0) <@{user}> (joined <!date^1766500000^{{date_short_pretty}} at {{time}}|", text)
        self.assert_queue()

    def test_nevermind_removes_a_mentioned_student(self):
        self.join("U1", "U2")
        self.assertIn("Successfully removed", self.command("/nevermind <@U1|sam>", TA))
        self.assertIn("Invalid user argument", self.command("/nevermind @sam", TA))
        self.assert_queue("U2")

    def test_ta_list_add_and_remove(self):
        self.assertIn("Updated", self.command("/ta add <@UTA2|bob>", TA))
        self.assertIn("already a TA", self.command("/ta add <@UTA2|bob>", TA))
        self.assertIn("<@UTA1> (alice)\n<@UTA2> (bob)", self.command("/ta", "UTA2"))
        self.assertIn("Updated", self.command("/ta rmv <@UTA1|alice>", "UTA2"))
        self.assertIn("not currently a TA", self.command("/ta rmv <@UTA1|alice>", "UTA2"))
        self.assertIn("only TA", self.command("/ta rmv <@UTA2|bob>", "UTA2"))
        # UTA1 is still in the JSON file, which is only imported once and must not restore their access.
        self.assertIn("TA command only", self.command("/ta", TA))
        TA_DICT_PATH.write_text("corrupt")
        self.assertIn("<@UTA2>", self.command("/ta", "UTA2"))

    def test_bottest_checks_the_server_and_slack(self):
        self.set_token(TOKEN)
        scopes = ", ".join(REQUIRED_SCOPES)
        with slack_replies(Reply({"ok": True}, X_OAuth_Scopes=scopes), Reply({"ok": True})) as urlopen:
            text = self.command("/bottest a b", TA)
        self.assertIn("args: ['a', 'b']", text)
        self.assertIn("[OK] Schema: up to date", text)
        self.assertIn("[OK] Slack: ", text)
        self.assertIn("[OK] DM: ", text)
        self.assertNotIn("[FAIL]", text)
        self.assertIn(b"channel=UTA1", urlopen.call_args.args[0].data)

        refused = Reply({"ok": False, "error": "messages_tab_disabled"})
        with slack_replies(Reply({"ok": True}, X_OAuth_Scopes="commands,im:write,files:write"), refused):
            text = self.command("/bottest", TA)
        self.assertIn("[FAIL] Slack scopes: missing chat:write.", text)
        self.assertIn("[FAIL] DM: Slack doesn't allow the bot to message this user", text)


class ErrorLogCommandTest(BotTestCase):
    def errorlog(self, seconds_per_call):
        """Run /errorlog with a fake clock; return (reply, seconds it took)."""
        clock = 0.0
        reply = {"ok": True, "channel": {"id": "D1"}, "upload_url": "https://files.example/x", "file_id": "F1"}

        def urlopen(request, timeout):
            nonlocal clock
            clock += min(seconds_per_call, timeout)
            if seconds_per_call > timeout:
                raise TimeoutError("timed out")
            return Reply(reply)

        with mock.patch.object(api.urllib.request, "urlopen", urlopen), \
                mock.patch.object(api.time, "monotonic", lambda: clock):
            return self.command("/errorlog", TA), clock

    def test_sends_the_log_or_shows_its_end_in_time(self):
        self.assertIn("No errors", self.command("/errorlog", TA))
        log("the logged failure")
        self.assertIn("the logged failure", self.command("/errorlog", TA))  # There is no bot token.
        self.set_token(TOKEN)
        self.assertIn(f"Sent {ERROR_LOG_PATH.name}", self.errorlog(0.25)[0])
        for seconds in (0.75, 5.0):  # Slow enough that the four calls can't all finish.
            with self.subTest(seconds=seconds):
                text, elapsed = self.errorlog(seconds)
                self.assertIn("the logged failure", text)
                self.assertLessEqual(elapsed, api.TIMEOUT_SECONDS)
        self.assertRegex(self.command("/errorlog clear", TA), re.escape(f"Cleared {ERROR_LOG_PATH.name}"))
        self.assertEqual(self.error_log(), "")


if __name__ == "__main__":
    unittest.main()
