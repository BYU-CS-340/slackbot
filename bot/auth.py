# Copyright 2025 Brigham Young University. All rights reserved.

import json
import sys

from bot.config import SLACKBOT_AUTHKEYS
from bot.messaging import send_message
from bot.models import Request
from bot.queue_db import PersistentQueue


def load_slackbot_auth() -> dict[str, str]:
    try:
        with SLACKBOT_AUTHKEYS.open("r") as f:
            slackbot_auth = json.load(f)
    except FileNotFoundError as e:
        raise FileNotFoundError("The provided file was not found.") from e

    return slackbot_auth


def require_ta_or_halt(req: Request, msg: str = "") -> None:
    p = PersistentQueue()
    if not p.is_user_a_ta(req.requester_id):
        send_message("TA command only, sorry. " + msg)
        sys.exit()
