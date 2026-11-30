# Copyright 2025 Brigham Young University. All rights reserved.
"""Entry point invoked by index.php: python3 slackbot.py <get_json> <post_json>"""

import json
import sys
import traceback

from bot.handlers.consent import handle_interaction
from bot.router import run_action
from bot.slack.request import extract_info, parse_args
from bot.storage.errorlog import log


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


def run(argv: list[str]) -> None:
    http_get_data, http_post_data = parse_args(argv)
    if "payload" in http_post_data:
        run_interaction(http_post_data["payload"])
        return
    request = extract_info(http_post_data)
    run_action(request)


if __name__ == "__main__":
    run(sys.argv)
