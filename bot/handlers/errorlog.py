# Copyright 2025 Brigham Young University. All rights reserved.

import urllib.error

from bot.slack.api import send_file_to_user, SlackApiError
from bot.slack.request import Request
from bot.slack.responses import send_message
from bot.storage.errorlog import LOG_PATH


def handle_errorlog(req: Request) -> None:
    if req.args == ["clear"]:
        clear_errorlog()
        return
    if req.args:
        send_message("Usage: /errorlog to get the error log, or /errorlog clear to empty it.")
        return
    try:
        content = LOG_PATH.read_bytes()
    except FileNotFoundError:
        content = b""
    if not content:
        send_message("No errors have been logged.")
        return
    try:
        send_file_to_user(req.requester_id, LOG_PATH.name, content,
                          comment=f"Bot error log ({len(content):,} bytes).")
    except (SlackApiError, urllib.error.URLError, TimeoutError, OSError, KeyError) as e:
        # Fall back to showing the end of the log privately.
        tail = content.decode(errors="replace")[-3000:]
        send_message(f"Couldn't send {LOG_PATH.name} as a file ({e}). Last part of the log:\n```{tail}```")
        return
    send_message(f"Sent {LOG_PATH.name} to you in a direct message from the bot.")


def clear_errorlog() -> None:
    try:
        size = LOG_PATH.stat().st_size
    except FileNotFoundError:
        size = 0
    if size == 0:
        send_message("The error log is already empty.")
        return
    LOG_PATH.write_bytes(b"")
    send_message(f"Cleared {LOG_PATH.name} ({size:,} bytes).")
