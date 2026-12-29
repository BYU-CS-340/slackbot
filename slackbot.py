# Copyright 2025 Brigham Young University. All rights reserved.
"""Entry point invoked by index.php, which writes the HTTP request to stdin as JSON:
{"body": <raw POST body>, "timestamp": <X-Slack-Request-Timestamp>, "signature": <X-Slack-Signature>,
 "received_at": <Unix time, optional>}
"""

import json
import sys
import traceback
from typing import Any
from bot import deadline
from bot.config import ConfigError, load_slackbot_auth, private_dir_problem, PRIVATE_DIR
from bot.errors import category_of, explain, is_database_busy
from bot.handlers.consent import handle_interaction
from bot.router import run_action
from bot.slack.request import extract_info, parse_body
from bot.slack.responses import send_message
from bot.slack.signature import is_valid_signature
from bot.storage.errorlog import log, set_context

# Tells index.php to answer with HTTP 401.
EXIT_UNAUTHORIZED = 77
# The bot refused to start. index.php answers with HTTP 500 and logs stderr.
EXIT_UNSAFE_CONFIG = 78


def parse_request(raw_request: str) -> dict[str, Any]:
    try:
        request = json.loads(raw_request)
    except ValueError:
        return {}
    return request if isinstance(request, dict) else {}


def authenticate(request: dict[str, Any]) -> str:
    """Return the request body if Slack signed it; otherwise exit without running anything."""
    try:
        secret = load_slackbot_auth().get("SLACK_SIGNING_SECRET")
        if not isinstance(secret, str) or not secret:
            raise ConfigError("SLACK_SIGNING_SECRET is not set")
    except ConfigError as e:
        log(f"Rejected a request because the signing secret could not be loaded: {e}", category_of(e))
        sys.exit(EXIT_UNAUTHORIZED)

    # Failures below aren't logged: anyone can trigger them, which would flood the log.
    try:
        body = request["body"]
        if is_valid_signature(secret, body, request["timestamp"], request["signature"]):
            return body
    except (ValueError, KeyError, TypeError, AttributeError):  # Malformed, so not from Slack.
        pass
    sys.exit(EXIT_UNAUTHORIZED)


def run_interaction(raw_payload: str) -> None:
    # Slack shows "We had some trouble connecting" unless the reply is valid JSON,
    # so any failure here must still produce a well-formed response.
    try:
        payload = json.loads(raw_payload)
        set_context("form submission", payload.get("user", {}).get("id", ""))
        handle_interaction(payload)
    except Exception as e:
        log("Modal submission failed:\n" + traceback.format_exc(), category_of(e))
        message = explain(e)
        if not is_database_busy(e):
            message += " Use /wait to check whether you joined."
        print(json.dumps({"response_action": "errors", "errors": {"group_consent": message}}))


def run_command(http_post_data: dict[str, str]) -> None:
    command = http_post_data.get("command", "")
    set_context(command, http_post_data.get("user_id", ""))
    try:
        run_action(extract_info(http_post_data))
    except Exception as e:
        log(f"Command {command} failed:\n" + traceback.format_exc(), category_of(e))
        message = explain(e)
        if not is_database_busy(e):
            message += " Use /queue to check the queue before trying again."
        send_message(message)


def run(raw_request: str) -> None:
    request = parse_request(raw_request)
    deadline.start(request.get("received_at"))
    # Checked before anything else, because even logging would write inside the web root.
    if problem := private_dir_problem(PRIVATE_DIR):
        print(f"Refusing to run: {problem}", file=sys.stderr)
        sys.exit(EXIT_UNSAFE_CONFIG)
    http_post_data = parse_body(authenticate(request))
    if "payload" in http_post_data:
        run_interaction(http_post_data["payload"])
        return
    run_command(http_post_data)


if __name__ == "__main__":
    run(sys.stdin.read())
