# Copyright 2025 Brigham Young University. All rights reserved.

# Diagnostics for modal submissions. Output can't go to stdout/stderr because
# index.php returns both to Slack, and anything that isn't JSON breaks the modal.

from datetime import datetime
from pathlib import Path

LOG_PATH = Path("./db/error.log")


def log(msg: str) -> None:
    try:
        LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        with LOG_PATH.open("a") as f:
            f.write(f"[{datetime.now().isoformat(timespec='seconds')}] {msg}\n")
    except OSError:
        pass  # Logging must never break the response to Slack.
