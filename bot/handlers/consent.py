# Copyright 2025 Brigham Young University. All rights reserved.

import json
from typing import Any

from bot import deadline
from bot.config import load_slackbot_auth
from bot.errors import category_of
from bot.formatting import total_ahead
from bot.slack import api as slack_api
from bot.slack.request import Request
from bot.slack.responses import send_message
from bot.storage.errorlog import log
from bot.storage.queue_db import PersistentQueue


def open_consent_modal(req: Request) -> None:
    if not load_slackbot_auth().get("SLACK_BOT_TOKEN") or not req.trigger_id:
        log("Could not open the consent form: SLACK_BOT_TOKEN or trigger_id is missing", "configuration")
        send_message("Could not open the join form. Please contact a TA; you have not joined the queue.")
        return
    view = {
        "type": "modal", "callback_id": "inperson_consent",
        # Slack returns this with the submission, which doesn't say which channel the command came from.
        "private_metadata": json.dumps({"response_url": req.response_url}),
        "title": {"type": "plain_text", "text": "In-person passoff"},
        "submit": {"type": "plain_text", "text": "Join queue"},
        "close": {"type": "plain_text", "text": "Cancel"},
        "blocks": [
            {"type": "section", "text": {"type": "mrkdwn", "text":
                "Are you comfortable doing your passoff with a group? Choose either option. "
                "Your choice will not affect your place in the queue."}},
            {"type": "input", "block_id": "group_consent",
             "label": {"type": "plain_text", "text": "Group passoff preference"},
             "element": {"type": "radio_buttons", "action_id": "choice", "options": [
                 {"text": {"type": "plain_text", "text": "Yes, a group is fine"}, "value": "yes"},
                 {"text": {"type": "plain_text", "text": "No, individual passoff please"}, "value": "no"},
             ]}},
        ],
    }
    try:
        slack_api.call("views.open", min(slack_api.TIMEOUT_SECONDS, deadline.remaining()), trigger_id=req.trigger_id, view=json.dumps(view))
    except slack_api.SlackApiError as e:
        log(f"Could not open the consent form: {type(e).__name__}: {e}", category_of(e))
        send_message("Could not open the join form. Please try /passoff-inperson again. "
                     "You have not joined the queue.")


def announce_join(view: dict[str, Any], user_id: str, position: int, total: int) -> bool:
    """Tell the channel that a student joined. Never raises, because they are already in the queue."""
    try:
        response_url = json.loads(view.get("private_metadata") or "{}").get("response_url", "")
        slack_api.post_to_channel(
            response_url,
            f"<@{user_id}> was added to the in-person passoff queue. There are {position} people in front of them "
            f"in that queue, and {total} in front of them across both queues.",
            min(slack_api.TIMEOUT_SECONDS, deadline.remaining()),
        )
        return True
    except Exception as e:
        log(f"Could not announce in the channel that {user_id} joined: {type(e).__name__}: {e}", category_of(e))
        return False


def handle_interaction(payload: dict[str, Any]) -> None:
    view = payload.get("view", {})
    if payload.get("type") != "view_submission" or view.get("callback_id") != "inperson_consent":
        return
    selected = (view.get("state", {}).get("values", {}).get("group_consent", {})
                .get("choice", {}).get("selected_option") or {})
    choice = selected.get("value")
    if choice not in ("yes", "no"):
        print(json.dumps({"response_action": "errors", "errors": {
            "group_consent": "Please choose Yes or No before joining."
        }}))
        return
    user_id = payload.get("user", {}).get("id")
    view_id = view.get("id")
    if not isinstance(user_id, str) or not user_id or not isinstance(view_id, str) or not view_id:
        return
    position = PersistentQueue().add_user_to_queue(
        user_id, "inperson", group_ok=choice == "yes", view_id=view_id
    )
    if position is None:
        message = "This form was already processed or you are already in a queue. Use /wait to check your place."
    else:
        preference = "Group passoff is OK." if choice == "yes" else "Individual passoff only."
        total = total_ahead(PersistentQueue(), user_id)
        message = (f"You joined the in-person queue with {position} people ahead in that queue "
                   f"({total} ahead across both queues). "
                   f"{preference} Use /wait to check your place or /nevermind to leave.")
        if not announce_join(view, user_id, position, total):
            message += (" The channel message may not have been posted, but you are in the queue. "
                        "TAs can see you with /queue.")
    print(json.dumps({"response_action": "update", "view": {
        "type": "modal", "title": {"type": "plain_text", "text": "Passoff queue"},
        "close": {"type": "plain_text", "text": "Done"},
        "blocks": [{"type": "section", "text": {"type": "plain_text", "text": message}}],
    }}))
