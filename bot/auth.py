# Copyright 2025 Brigham Young University. All rights reserved.

import sys

from bot.slack.request import Request
from bot.slack.responses import send_message
from bot.storage.ta_db import TaList


def is_user_a_ta(user_id: str) -> bool:
    return user_id in TaList().get_all()


def require_ta_or_halt(req: Request, msg: str = "") -> None:
    if not is_user_a_ta(req.requester_id):
        send_message("TA command only, sorry. " + msg)
        sys.exit()
