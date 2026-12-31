# Copyright 2025 Brigham Young University. All rights reserved.

import re

from bot.checks import check_dm, check_slack, run_checks
from bot.formatting import build_dm_warning, build_mentions, build_queues_string
from bot.slack.notify import send_dms
from bot.slack.request import parse_arg_as_user, Request
from bot.slack.responses import send_error, send_message
from bot.storage.queue_db import IndividualPassoffRequired, PersistentQueue
from bot.storage.ta_db import LastTaError, TaList


def handle_next(req: Request) -> None:
    p = PersistentQueue()
    queue_type = None if req.action == "next" else req.action.removeprefix("next-")
    entry = p.next_entry(queue_type)
    if entry is None:
        label = "either queue" if queue_type is None else ("the in-person queue" if queue_type == "inperson" else "the online queue")
        send_message(f"Hmm, no one is in {label}, so nothing was done.")
        return
    if entry.queue_type == "online":
        label, instruction = "online", f"Please DM <@{req.requester_id}> the link to your Zoom meeting."
    else:
        label, instruction = "in-person", "Please come in."
    report = send_dms([entry.user], f"You are up for your {label} passoff with <@{req.requester_id}>. {instruction}")
    send_message(f"You are up <@{entry.user}>. {instruction}" + build_dm_warning(report, req.requester_id),
                 private=False)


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
    report = send_dms(users, f"You are up for your in-person group passoff with <@{req.requester_id}>. Please come in.")
    send_message(f"You are up {build_mentions(users)}. Please come in." + build_dm_warning(report, req.requester_id),
                 private=False)


def handle_clear_queue(req: Request) -> None:
    entries = PersistentQueue().clear_queue()
    if not entries:
        send_message("Ain't nobody here.")
        return
    send_message(f"The following {len(entries)} people were cleared from both queues:\n{build_queues_string(entries)}", private=False)


def handle_close_queue(req: Request) -> None:
    entries = PersistentQueue().clear_queue()
    send_message(
        "Closing both queues for the night.\n\nSorry we couldn't get to everyone, "
        "but don't worry--if you were on either queue an hour before the official closing time "
        "(according to the schedule, not this message), you can still get credit tomorrow "
        "as if you had passed off today."
        f"\n\n{build_queues_string(entries)}"
        "\n\n'Night, y'all!",
        private=False,
    )


def handle_ta(req: Request) -> None:
    ta_list = TaList()

    if len(req.args) == 0:
        ta_dict = ta_list.get_all()
        ta_list_string = "\n".join([f"<@{ta_id}> ({ta_dict[ta_id]})" for ta_id in ta_dict])
        send_message(f"Current TA list:\n{ta_list_string}")
        return
    if len(req.args) != 2:
        send_error("Invalid usage. This command needs 0 or 2 arguments.")
        return

    subcmd = req.args[0]
    specified_user_id, specified_user_name = parse_arg_as_user(req.args[1])

    if subcmd == "add":
        if not ta_list.add(specified_user_id, specified_user_name):
            send_message("User is already a TA.")
            return

    elif subcmd == "rmv":
        try:
            removed = ta_list.remove(specified_user_id)
        except LastTaError:
            send_message("That is the only TA. Add another TA before removing them.")
            return
        if not removed:
            send_message("User is not currently a TA.")
            return

    else:
        send_error("Invalid usage. Valid subcommands are '/ta add <user>' and '/ta rmv <user>'")
        return

    send_message("Updated TA list successfully.")


def handle_bottest(req: Request) -> None:
    msg = f"action: '{req.action}'\nargs: {req.args}\nrequester_id: '{req.requester_id}'"
    checks = "\n".join(str(check) for check in run_checks() + check_slack() + check_dm(req.requester_id))
    send_message(f"{msg}\n\nSetup checks:\n{checks}")

