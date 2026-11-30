# Copyright 2025 Brigham Young University. All rights reserved.
"""Entry point invoked by index.php: python3 slackbot.py <get_json> <post_json>"""

import json
import sys

from bot.handlers.consent import handle_interaction
from bot.parsing import extract_info, parse_args
from bot.router import run_action


def run(argv: list[str]) -> None:
    http_get_data, http_post_data = parse_args(argv)
    if "payload" in http_post_data:
        handle_interaction(json.loads(http_post_data["payload"]))
        return
    request = extract_info(http_post_data)
    run_action(request)


if __name__ == "__main__":
    run(sys.argv)
