# Copyright 2025 Brigham Young University. All rights reserved.

import json
import time
import urllib.parse
import urllib.request
from typing import Any

from bot.config import load_slackbot_auth

# Slack gives slash commands 3 seconds to respond, so keep every call short.
TIMEOUT_SECONDS = 2


class SlackApiError(Exception):
    pass


def time_left(deadline: float) -> float:
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise TimeoutError("Slack took too long to respond")
    return remaining


def call(method: str, timeout: float = TIMEOUT_SECONDS, **params: Any) -> dict[str, Any]:
    """Call a Slack Web API method with form-encoded params; raise SlackApiError unless ok."""
    token = load_slackbot_auth().get("SLACK_BOT_TOKEN")
    if not token:
        raise SlackApiError("SLACK_BOT_TOKEN is not set")
    request = urllib.request.Request(
        f"https://slack.com/api/{method}",
        data=urllib.parse.urlencode(params).encode(),
        headers={"Authorization": f"Bearer {token}"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        result = json.load(response)
    if not result.get("ok"):
        raise SlackApiError(f"{method}: {result.get('error', 'unknown error')}")
    return result


def send_file_to_user(user_id: str, filename: str, content: bytes, comment: str = "") -> None:
    """DM a file to a user. Requires the files:write and im:write bot scopes.

    All four requests share one deadline, so the command can still reply in time.
    """
    deadline = time.monotonic() + TIMEOUT_SECONDS
    channel_id = call("conversations.open", time_left(deadline), users=user_id)["channel"]["id"]
    upload = call("files.getUploadURLExternal", time_left(deadline), filename=filename, length=len(content))
    with urllib.request.urlopen(
        urllib.request.Request(upload["upload_url"], data=content, method="POST"),
        timeout=time_left(deadline),
    ):
        pass
    call(
        "files.completeUploadExternal",
        time_left(deadline),
        files=json.dumps([{"id": upload["file_id"], "title": filename}]),
        channel_id=channel_id,
        initial_comment=comment,
    )
