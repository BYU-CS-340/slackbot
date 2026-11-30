# Copyright 2025 Brigham Young University. All rights reserved.

from bot.auth import require_ta_or_halt
from bot.formatting import build_queues_string, total_ahead
from bot.handlers.consent import open_consent_modal  # noqa: F401 (used once the modal is re-enabled)
from bot.messaging import send_message
from bot.models import Request
from bot.parsing import parse_arg_as_user
from bot.queue_db import PersistentQueue


def handle_wait(req: Request) -> None:
    p = PersistentQueue()
    entries = p.get_entries()
    online = sum(kind == "online" for _, kind in entries)
    msg = f"There are {len(entries)} people across both queues ({online} online, {len(entries) - online} in-person)!"
    for position, (user, kind) in enumerate(entries):
        if user == req.requester_id:
            local_position = sum(other_kind == kind for _, other_kind in entries[:position])
            label = "in-person" if kind == "inperson" else kind
            msg += f" You are in the {label} queue, with {local_position} people ahead in that queue and {position} ahead across both queues."
            break
    send_message(msg)


def handle_passoff(req: Request) -> None:
    if req.action == "passoff":
        send_message("Please choose /passoff-online or /passoff-inperson to join a queue.")
        return
    queue_type = req.action.removeprefix("passoff-")
    p = PersistentQueue()
    if queue_type == "inperson":
        if p.is_user_in_queue(req.requester_id):
            send_message("You're already in a passoff queue! Use /nevermind before joining a different queue.")
            return
        # open_consent_modal(req)
        # return
    position = p.add_user_to_queue(req.requester_id, queue_type)
    if position is None:
        send_message("You're already in a passoff queue! Use /nevermind before joining a different queue.")
        return
    label = "in-person" if queue_type == "inperson" else queue_type
    total = total_ahead(p, req.requester_id)
    send_message(f"You were added to the {label} passoff queue. There are {position} people in front of you "
                 f"in that queue, and {total} in front of you across both queues.", private=False)


def handle_nevermind(req: Request) -> None:
    if req.args:
        require_ta_or_halt(req, "Students can only remove themselves, by using /nevermind with no arguments.")
        user_id, _ = parse_arg_as_user(req.args[0])
        pronoun = "they"
    else:
        user_id = req.requester_id
        pronoun = "you"

    p = PersistentQueue()
    if not p.is_user_in_queue(user_id):
        send_message(f"Couldn't remove {pronoun} from the queue. Were {pronoun} in it?")
    else:
        p.remove_user_from_queue(user_id)
        send_message(f"Successfully removed {pronoun} from the queue.")


def handle_queue(req: Request) -> None:
    entries = PersistentQueue().get_entries()
    send_message(f"There are {len(entries)} people across both queues.\n{build_queues_string(entries)}")
