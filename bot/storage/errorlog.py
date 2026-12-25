# Copyright 2025 Brigham Young University. All rights reserved.

# Diagnostics that TAs can read with /errorlog. They can't go to stdout because
# index.php returns it to Slack, and anything that isn't JSON breaks the reply.

from datetime import datetime

from bot.config import ERROR_LOG_PATH as LOG_PATH


def log(msg: str) -> None:
    try:
        LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        with LOG_PATH.open("a") as f:
            f.write(f"[{datetime.now().isoformat(timespec='seconds')}] {msg}\n")
    except OSError:
        pass  # Logging must never break the response to Slack.
