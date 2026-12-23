# Copyright 2025 Brigham Young University. All rights reserved.

import threading
import time

from bot.slack import api
from bot.storage.errorlog import log

# Slack gives slash commands 3 seconds, and the reply is only sent after this finishes.
DM_DEADLINE_SECONDS = 1.5


def send_dms(user_ids: list[str], text: str) -> None:
    """DM each user at the same time. Requires the chat:write bot scope.

    Failures are logged, never raised: the caller has already changed the queue and
    must still announce it in the channel.
    """
    def send(user_id: str) -> None:
        try:
            api.call("chat.postMessage", DM_DEADLINE_SECONDS, channel=user_id, text=text)
        except Exception as e:
            log(f"Could not DM {user_id}: {type(e).__name__}: {e}")

    # Daemon threads can't delay the reply: any still running are dropped at exit.
    threads = {user_id: threading.Thread(target=send, args=(user_id,), daemon=True) for user_id in user_ids}
    deadline = time.monotonic() + DM_DEADLINE_SECONDS
    for thread in threads.values():
        thread.start()
    for user_id, thread in threads.items():
        thread.join(max(0, deadline - time.monotonic()))
        if thread.is_alive():
            log(f"DM to {user_id} may not have been sent: Slack took too long to respond")
