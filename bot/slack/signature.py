# Copyright 2025 Brigham Young University. All rights reserved.
"""Verify that a request came from Slack.

See https://docs.slack.dev/authentication/verifying-requests-from-slack/
"""

import hashlib
import hmac
import time

# Reject old requests so a captured one can't be replayed later.
MAX_AGE_SECONDS = 60 * 5


def is_valid_signature(secret: str, body: str, timestamp: str, signature: str,
                       now: float | None = None) -> bool:
    if not secret or not timestamp.isascii() or not timestamp.isdigit():
        return False
    if abs((time.time() if now is None else now) - int(timestamp)) > MAX_AGE_SECONDS:
        return False
    digest = hmac.new(secret.encode(), f"v0:{timestamp}:{body}".encode(), hashlib.sha256)
    return hmac.compare_digest(f"v0={digest.hexdigest()}".encode(), signature.encode())
