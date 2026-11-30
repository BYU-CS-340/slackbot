# Copyright 2025 Brigham Young University. All rights reserved.

import json
import re

from bot.config import TA_DICT_PATH
from bot.formatting import build_queues_string
from bot.messaging import send_error, send_message
from bot.models import Request
from bot.parsing import parse_arg_as_user
from bot.queue_db import IndividualPassoffRequired, PersistentQueue


def handle_next(req: Request) -> None:
    p = PersistentQueue()
    queue_type = None if req.action == "next" else req.action.removeprefix("next-")
    entry = p.next_entry(queue_type)
    if entry is None:
        label = "either queue" if queue_type is None else ("the in-person queue" if queue_type == "inperson" else "the online queue")
        send_message(f"Hmm, no one is in {label}, so nothing was done.")
        return
    first, kind = entry
    instruction = f"Please DM <@{req.requester_id}> the link to your Zoom meeting." if kind == "online" else "Please come in."
    send_message(f"You are up <@{first}>. {instruction}", private=False)


def handle_next_group(req: Request) -> None:
    usage = "Usage: /next-group <number>. Enter a whole number from 1 to 5, for example /next-group 3."
    if len(req.args) != 1 or not re.fullmatch(r"[0-9]+", req.args[0]):
        send_message(usage)
        return
    try:
        count = int(req.args[0])
    except ValueError:
        send_message(usage)
        return
    if not 1 <= count <= 5:
        send_message(usage)
        return
    try:
        users = PersistentQueue().next_group(count)
    except IndividualPassoffRequired:
        send_message("The next student needs an individual passoff. Use /next-inperson "
                     "to call them before starting another group. No one was removed.")
        return
    if not users:
        send_message("Hmm, no one is in the in-person queue, so nothing was done.")
        return
    mentions = ", ".join(f"<@{user}>" for user in users)
    send_message(f"You are up {mentions}. Please come in.", private=False)


def handle_clear_queue(req: Request) -> None:
    p = PersistentQueue()
    entries = p.get_entries()
    if not entries:
        send_message("Ain't nobody here.")
        return
    p.clear_queue()
    send_message(f"The following {len(entries)} people were cleared from both queues:\n{build_queues_string(entries)}", private=False)


def handle_close_queue(req: Request) -> None:
    p = PersistentQueue()
    entries = p.get_entries()
    send_message(
        "Closing both queues for the night.\n\nSorry we couldn't get to everyone, "
        "but don't worry--if you were on either queue an hour before the official closing time "
        "(according to the schedule, not this message), you can still get credit tomorrow "
        "as if you had passed off today."
        f"\n\n{build_queues_string(entries)}"
        "\n\n'Night, y'all!",
        private=False,
    )
    p.clear_queue()


def handle_ta(req: Request) -> None:
    with TA_DICT_PATH.open("r") as f:
        ta_dict = json.load(f)

    if len(req.args) == 0:
        ta_list_string = "\n".join([f"<@{ta_dict[ta_id]}> ({ta_id})" for ta_id in ta_dict])
        send_message(f"Current TA list:\n{ta_list_string}")
        return
    if len(req.args) != 2:
        send_error("Invalid usage. This command needs 0 or 2 arguments.")
        return

    subcmd = req.args[0]
    specified_user_id, specified_user_name = parse_arg_as_user(req.args[1])

    if subcmd == "add":
        if specified_user_id in ta_dict:
            send_message("User is already a TA.")
            return
        ta_dict[specified_user_id] = specified_user_name

    elif subcmd == "rmv":
        if specified_user_id not in ta_dict:
            send_message("User is not currently a TA.")
            return
        del ta_dict[specified_user_id]

    else:
        send_error("Invalid usage. Valid subcommands are '/ta add <user>' and '/ta rmv <user>'")
        return

    with TA_DICT_PATH.open("w") as f:
        json.dump(ta_dict, f)
    send_message("Updated TA list successfully.")


def handle_bottest(req: Request) -> None:
    msg = f"action: '{req.action}'\nargs: {req.args}\nrequester_id: '{req.requester_id}'"
    send_message(msg)
