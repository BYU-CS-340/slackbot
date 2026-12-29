# Copyright 2025 Brigham Young University. All rights reserved.

# Diagnostics that TAs can read with /errorlog. They can't go to stdout because
# index.php returns it to Slack, and anything that isn't JSON breaks the reply.

import os
import re
from datetime import datetime
from pathlib import Path

from bot.config import ERROR_LOG_PATH as LOG_PATH

# When the log reaches this size it replaces error.log.1, so at most twice this much is kept.
MAX_LOG_BYTES = 256 * 1024
OLD_LOG_PATH = LOG_PATH.with_name(LOG_PATH.name + ".1")

# A safety net; callers shouldn't pass secrets in the first place.
SENSITIVE = re.compile(r"\bx(?:ox[a-z]|app)-[\w-]+|Bearer\s+[^\s'\"]+|https://hooks\.slack\.com/[^\s'\"]+")

_context = ""


def set_context(command: str, user_id: str = "") -> None:
    """Record which command is running; it is added to every later log entry."""
    global _context
    _context = " ".join(part for part in (command, user_id and f"by {user_id}") if part)


def log(msg: str, category: str = "internal") -> None:
    """Append an entry. Categories: configuration, database, slack_api, network, internal."""
    timestamp = datetime.now().astimezone().isoformat(timespec="seconds")
    context = f" [{_context}]" if _context else ""
    entry = SENSITIVE.sub("[redacted]", f"[{timestamp}] [{category}]{context} {msg}\n")
    try:
        LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        is_new = not LOG_PATH.exists()
        if not is_new and LOG_PATH.stat().st_size >= MAX_LOG_BYTES:
            os.replace(LOG_PATH, OLD_LOG_PATH)
            is_new = True
        with LOG_PATH.open("a", encoding="utf-8", errors="replace") as f:
            f.write(entry)
        if is_new:
            os.chmod(LOG_PATH, 0o660)
    except OSError:
        pass  # Logging must never break the response to Slack.


def read_logs() -> bytes:
    """Return the rotated log followed by the current one."""
    return b"".join(path.read_bytes() for path in _existing_logs())


def clear_logs() -> int:
    """Empty the logs and return how many bytes were removed."""
    size = sum(path.stat().st_size for path in _existing_logs())
    OLD_LOG_PATH.unlink(missing_ok=True)
    if LOG_PATH.exists():
        LOG_PATH.write_bytes(b"")
    return size


def _existing_logs() -> list[Path]:
    return [path for path in (OLD_LOG_PATH, LOG_PATH) if path.exists()]
