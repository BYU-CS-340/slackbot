"""Shared by all tests: signed Slack requests, fake Slack replies, and a clean bot for each test."""

import contextlib
import email.message
import gc
import hashlib
import hmac
import io
import json
import time
import unittest
import urllib.error
import urllib.parse
from unittest import mock

import slackbot
from bot.config import DB_PATH, ERROR_LOG_PATH, SLACKBOT_AUTHKEYS, TA_DICT_PATH
from bot.slack import api
from bot.storage.errorlog import OLD_LOG_PATH, set_context
from bot.storage.queue_db import PersistentQueue

SECRET = "test-signing-secret"
TOKEN = "xoxb-1234-secret"
TA = "UTA1"
RESPONSE_URL = "https://hooks.slack.com/commands/T1/2/private"


def sign(body, timestamp, secret=SECRET):
    return "v0=" + hmac.new(secret.encode(), f"v0:{timestamp}:{body}".encode(), hashlib.sha256).hexdigest()


def signed_request(fields, secret=SECRET, timestamp=None, received_at=None):
    """Build what index.php sends to slackbot.py."""
    body = urllib.parse.urlencode(fields)
    timestamp = str(int(time.time())) if timestamp is None else timestamp
    return json.dumps({"body": body, "timestamp": timestamp, "signature": sign(body, timestamp, secret),
                       "received_at": received_at})


def command_request(command, user_id="U1", secret=SECRET, timestamp=None, received_at=None, **fields):
    """Build a slash command such as "/ta add <@U2|bob>"."""
    name, _, text = command.partition(" ")
    return signed_request({"command": name, "text": text, "user_id": user_id, **fields},
                          secret, timestamp, received_at)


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


class Reply(io.BytesIO):
    """A successful HTTP reply from Slack."""

    def __init__(self, body, **headers):
        super().__init__(json.dumps(body).encode() if isinstance(body, dict) else body)
        self.headers = email.message.Message()
        for name, value in headers.items():
            self.headers[name.replace("_", "-")] = value


def http_error(code, **headers):
    return urllib.error.HTTPError("https://slack.com/api/x", code, "error", Reply({}, **headers).headers, io.BytesIO())


def slack_replies(*replies):
    """Replace the network with these replies, in order. Exceptions are raised."""
    return mock.patch.object(api.urllib.request, "urlopen", side_effect=replies)


class BotTestCase(unittest.TestCase):
    def setUp(self):
        gc.collect()  # Close leftover connections; Windows can't delete an open database.
        for path in (DB_PATH, ERROR_LOG_PATH, OLD_LOG_PATH):
            path.unlink(missing_ok=True)
        set_context("")
        SLACKBOT_AUTHKEYS.parent.mkdir(exist_ok=True)
        TA_DICT_PATH.write_text(json.dumps({TA: "alice"}))
        self.set_token(None)

    def set_token(self, token):
        SLACKBOT_AUTHKEYS.write_text(json.dumps({"SLACK_SIGNING_SECRET": SECRET, "SLACK_BOT_TOKEN": token}))

    def error_log(self):
        return ERROR_LOG_PATH.read_text() if ERROR_LOG_PATH.exists() else ""

    def command(self, command, user_id="U1", **fields):
        """Run a slash command and return the text of its reply."""
        return json.loads(run(command_request(command, user_id, **fields))[1])["text"]

    def join(self, *users, queue_type="online", group_ok=False):
        for user in users:
            PersistentQueue().add_user_to_queue(user, queue_type, group_ok=group_ok)

    def assert_queue(self, *users):
        self.assertEqual(PersistentQueue().get_users_in_queue(), list(users))
