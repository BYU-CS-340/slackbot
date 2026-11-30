# Copyright 2025 Brigham Young University. All rights reserved.

import json
import sys

from bot.config import TA_DICT_PATH
from bot.slack.request import Request
from bot.slack.responses import send_message


def is_user_a_ta(user_id: str) -> bool:
    with TA_DICT_PATH.open("r") as f:
        ta_user_ids = json.load(f)
    return user_id in ta_user_ids


def require_ta_or_halt(req: Request, msg: str = "") -> None:
    if not is_user_a_ta(req.requester_id):
        send_message("TA command only, sorry. " + msg)
        sys.exit()
