# Copyright 2025 Brigham Young University. All rights reserved.
"""Time budget for one request.

Slack drops a slash command that isn't answered within 3 seconds, so waiting on the
database and on Slack must fit in one shared budget that also covers Python's startup.
"""

import time

BUDGET_SECONDS = 2.5

_deadline: float | None = None


def start(received_at: object = None) -> None:
    """Start the budget. received_at is the Unix time at which the web server got the request."""
    global _deadline
    elapsed = 0.0
    if isinstance(received_at, (int, float)):
        elapsed = max(0.0, time.time() - received_at)
    _deadline = time.monotonic() + BUDGET_SECONDS - elapsed


def remaining() -> float:
    if _deadline is None:
        return BUDGET_SECONDS
    return max(0.0, _deadline - time.monotonic())
