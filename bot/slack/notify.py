# Copyright 2025 Brigham Young University. All rights reserved.

import threading
import time
from typing import NamedTuple

from bot import deadline
from bot.config import ConfigError
from bot.errors import category_of
from bot.slack import api
from bot.storage.errorlog import log

# The most time to spend on DMs. The request's remaining budget can shorten it, because
# the reply to Slack is only sent after this finishes.
DM_DEADLINE_SECONDS = 2.0


class DmReport(NamedTuple):
    failed: dict[str, str]  # {user ID: reason}; the DM was not delivered.
    unconfirmed: list[str]  # The DM may or may not have been delivered.


def send_dms(user_ids: list[str], text: str) -> DmReport:
    """DM each user at the same time. Requires the chat:write bot scope.

    Problems are logged and reported, never raised: the caller has already changed the
    queue and must still announce it in the channel. An unconfirmed DM is not sent again,
    because the student could get it twice.
    """
    seconds = min(DM_DEADLINE_SECONDS, deadline.remaining())
    errors: dict[str, Exception] = {}

    def send(user_id: str) -> None:
        try:
            # Finish slightly early so that the real error is recorded, not just a late thread.
            api.call("chat.postMessage", seconds * 0.95, channel=user_id, text=text)
        except Exception as e:
            errors[user_id] = e

    # Daemon threads can't delay the reply: any still running are dropped at exit.
    threads = {}
    stop_waiting_at = time.monotonic() + seconds
    for user_id in user_ids:
        thread = threading.Thread(target=send, args=(user_id,), daemon=True)
        try:
            thread.start()
        except RuntimeError as e:  # The server's process limit was reached.
            errors[user_id] = e
        else:
            threads[user_id] = thread

    report = DmReport({}, [])
    for user_id in user_ids:
        if user_id in threads:
            threads[user_id].join(max(0, stop_waiting_at - time.monotonic()))
        error = errors.get(user_id)
        if error is None and user_id in threads and threads[user_id].is_alive():
            report.unconfirmed.append(user_id)
            log(f"DM to {user_id} may not have been sent: Slack took too long to respond", "network")
        elif isinstance(error, api.SlackApiError) and error.outcome_unknown:
            report.unconfirmed.append(user_id)
            log(f"DM to {user_id} may not have been sent: {error}", category_of(error))
        elif error is not None:
            report.failed[user_id] = _reason(error)
            log(f"Could not DM {user_id}: {type(error).__name__}: {error}", category_of(error))
    return report


def _reason(error: Exception) -> str:
    if isinstance(error, api.SlackApiError):
        return error.advice
    if isinstance(error, ConfigError):
        return "The bot token isn't set up correctly on the server."
    return "The bot had an internal problem."
