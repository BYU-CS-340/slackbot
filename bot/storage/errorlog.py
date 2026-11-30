# Copyright 2025 Brigham Young University. All rights reserved.

# Diagnostics for modal submissions. Output can't go to stdout/stderr because
# index.php returns both to Slack, and anything that isn't JSON breaks the modal.

from datetime import datetime

from bot.config import ERROR_LOG_PATH as LOG_PATH


def log(msg: str) -> None:
    try:
        LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        with LOG_PATH.open("a") as f:
            f.write(f"[{datetime.now().isoformat(timespec='seconds')}] {msg}\n")
    except OSError:
        pass  # Logging must never break the response to Slack.
