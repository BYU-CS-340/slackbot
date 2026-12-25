# Copyright 2025 Brigham Young University. All rights reserved.
"""Entry point invoked by index.php, which writes the HTTP request to stdin as JSON:
{"body": <raw POST body>, "timestamp": <X-Slack-Request-Timestamp>, "signature": <X-Slack-Signature>}
"""

import json
import sys
import traceback

from bot.config import load_slackbot_auth
from bot.handlers.consent import handle_interaction
from bot.router import run_action
from bot.slack.request import extract_info, parse_body
from bot.slack.responses import send_message
from bot.slack.signature import is_valid_signature
from bot.storage.errorlog import log

# Tells index.php to answer with HTTP 401.
EXIT_UNAUTHORIZED = 77


def authenticate(raw_request: str) -> str:
    """Return the request body if Slack signed it; otherwise exit without running anything."""
    try:
        secret = load_slackbot_auth().get("SLACK_SIGNING_SECRET")
        if not isinstance(secret, str) or not secret:
            raise ValueError("SLACK_SIGNING_SECRET is not set")
    except Exception:
        log("Rejected a request because the signing secret could not be loaded:\n" + traceback.format_exc())
        sys.exit(EXIT_UNAUTHORIZED)

    # Failures below aren't logged: anyone can trigger them, which would flood the log.
    try:
        request = json.loads(raw_request)
        body = request["body"]
        if is_valid_signature(secret, body, request["timestamp"], request["signature"]):
            return body
    except (ValueError, KeyError, TypeError, AttributeError):
        pass
    sys.exit(EXIT_UNAUTHORIZED)


def run_interaction(raw_payload: str) -> None:
    # Slack shows "We had some trouble connecting" unless the reply is valid JSON,
    # so any failure here must still produce a well-formed response.
    try:
        payload = json.loads(raw_payload)
        handle_interaction(payload)
    except Exception:
        log("Modal submission failed:\n" + traceback.format_exc())
        print(json.dumps({"response_action": "errors", "errors": {
            "group_consent": "Something went wrong. Use /wait to check whether you joined, "
                             "or try /passoff-inperson again.",
        }}))


def run_command(http_post_data: dict[str, str]) -> None:
    try:
        run_action(extract_info(http_post_data))
    except Exception:
        log(f"Command {http_post_data.get('command')} failed:\n" + traceback.format_exc())
        send_message("Something went wrong and the error was logged. Please contact a TA. "
                     "Use /queue to check the queue before trying again.")


def run(raw_request: str) -> None:
    http_post_data = parse_body(authenticate(raw_request))
    if "payload" in http_post_data:
        run_interaction(http_post_data["payload"])
        return
    run_command(http_post_data)


if __name__ == "__main__":
    run(sys.stdin.read())
