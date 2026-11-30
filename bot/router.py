# Copyright 2025 Brigham Young University. All rights reserved.

from typing import Callable

from bot.auth import require_ta_or_halt
from bot.handlers.errorlog import handle_errorlog
from bot.handlers.student import handle_nevermind, handle_passoff, handle_queue, handle_wait
from bot.handlers.ta import (
    handle_bottest,
    handle_clear_queue,
    handle_close_queue,
    handle_next,
    handle_next_group,
    handle_ta,
)
from bot.slack.request import Request
from bot.slack.responses import send_error

STUDENT_HANDLERS: dict[str, Callable[[Request], None]] = {
    "wait": handle_wait,
    "passoff": handle_passoff,
    "passoff-online": handle_passoff,
    "passoff-inperson": handle_passoff,
    "nevermind": handle_nevermind,
    "queue": handle_queue,
}

TA_ONLY_HANDLERS: dict[str, Callable[[Request], None]] = {
    "next": handle_next,
    "next-online": handle_next,
    "next-inperson": handle_next,
    "next-group": handle_next_group,
    "clearqueue": handle_clear_queue,
    "closequeue": handle_close_queue,
    "ta": handle_ta,
    "bottest": handle_bottest,
    "errorlog": handle_errorlog,
}


def run_action(req: Request) -> None:
    if req.action in STUDENT_HANDLERS:
        STUDENT_HANDLERS[req.action](req)
        return

    if req.action in TA_ONLY_HANDLERS:
        require_ta_or_halt(req)
        TA_ONLY_HANDLERS[req.action](req)
        return

    send_error(f"Unrecognized action: '{req.action}'. Args were '{req.args}'")
