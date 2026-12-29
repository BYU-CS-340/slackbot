# Copyright 2025 Brigham Young University. All rights reserved.

import re
import urllib.parse
from typing import Any

from bot.slack.responses import send_error


class Request:
    """A parsed slash command."""

    def __init__(self, action: str, args: list[str], requester_id: str,
                 trigger_id: str = "", response_url: str = "") -> None:
        self.action: str = action
        self.args: list[str] = args
        self.requester_id: str = requester_id
        self.trigger_id: str = trigger_id
        # Lets the bot reply in the command's channel later (up to 5 times within 30 minutes).
        self.response_url: str = response_url


def parse_body(body: str) -> dict[str, str]:
    """Parse a form-encoded body. Commands without arguments send a blank "text" field, so keep blanks."""
    return dict(urllib.parse.parse_qsl(body, keep_blank_values=True))


def require_field(field: str, data: dict[str, Any], err_msg: str = "") -> str:
    if field not in data:
        send_error(f"Failed to parse HTTP request: Could not find field '{field}'. {err_msg}")
        exit(1)
    value = data[field]
    if not isinstance(value, str):
        send_error(f"Failed to parse HTTP request: Field '{field}' is not a string.")
        exit(1)
    return value


def extract_info(http_post_data: Any) -> Request:
    action = require_field("command", http_post_data)
    action = action[1:]  # Remove leading "/" character

    args_str = require_field("text", http_post_data)
    args = args_str.strip().split(" ")  # replace "arg1 arg2" with ["arg1", "arg2"],
    args = [a for a in args if a != ""]  # filter out empty-string args

    requester_id = require_field("user_id", http_post_data)

    return Request(action, args, requester_id, http_post_data.get("trigger_id", ""),
                   http_post_data.get("response_url", ""))


def parse_arg_as_user(raw_arg: str) -> tuple[str, str]:
    # Slack sends escaped mentions as <@U123|name> or, sometimes, just <@U123>.
    # A plain "@name" means the slash command doesn't have
    # "Escape channels, users, and links sent to your app" enabled in the Slack app config.
    match = re.search(r"<@([A-Z0-9]+)(?:\|([^>]*))?>", raw_arg)
    if not match:
        send_error(f"Invalid user argument '{raw_arg}'. Does that user not exist, or did you forget to @-mention them? "
                   "(If you did @-mention them, the slash command needs user escaping enabled in the Slack app settings.)")
    user_id, user_name = match.groups()
    return user_id, user_name or user_id
