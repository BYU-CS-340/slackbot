# Copyright 2025 Brigham Young University. All rights reserved.

from bot.errors import category_of
from bot.slack.api import send_file_to_user, SlackApiError
from bot.slack.request import Request
from bot.slack.responses import send_message
from bot.storage.errorlog import LOG_PATH, clear_logs, log, read_logs


def handle_errorlog(req: Request) -> None:
    if req.args == ["clear"]:
        clear_errorlog()
        return
    if req.args:
        send_message("Usage: /errorlog to get the error log, or /errorlog clear to empty it.")
        return
    try:
        content = read_logs()
    except OSError as e:
        send_message(f"Couldn't read {LOG_PATH.name} ({e.strerror}). Check the permissions of the db folder.")
        return
    if not content:
        send_message("No errors have been logged.")
        return
    try:
        send_file_to_user(req.requester_id, LOG_PATH.name, content,
                          comment=f"Bot error log ({len(content):,} bytes).")
    except Exception as e:
        # This is how TAs diagnose every other failure, so always show at least the end of the log.
        log(f"Could not send the error log: {type(e).__name__}: {e}", category_of(e))
        reason = e.advice if isinstance(e, SlackApiError) else "The bot token may not be set up correctly."
        tail = content.decode(errors="replace")[-3000:].replace("```", "'''")
        send_message(f"Couldn't send {LOG_PATH.name} as a file. {reason} Last part of the log:\n```{tail}```")
        return
    send_message(f"Sent {LOG_PATH.name} to you in a direct message from the bot.")


def clear_errorlog() -> None:
    try:
        size = clear_logs()
    except OSError as e:
        send_message(f"Couldn't clear {LOG_PATH.name} ({e.strerror}). Check the permissions of the db folder.")
        return
    if size == 0:
        send_message("The error log is already empty.")
        return
    send_message(f"Cleared {LOG_PATH.name} ({size:,} bytes).")
