# Copyright 2025 Brigham Young University. All rights reserved.

import json
import urllib.error
import urllib.request
from typing import Any

from bot.auth import load_slackbot_auth
from bot.formatting import total_ahead
from bot.messaging import send_message
from bot.models import Request
from bot.queue_db import PersistentQueue


def open_consent_modal(req: Request) -> None:
    token = load_slackbot_auth()["SLACK_BOT_TOKEN"]
    if not token or not req.trigger_id:
        send_message("Could not open the join form. Please contact a TA; you have not joined the queue.")
        return
    view = {
        "type": "modal", "callback_id": "inperson_consent",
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
    request = urllib.request.Request(
        "https://slack.com/api/views.open",
        data=json.dumps({"trigger_id": req.trigger_id, "view": view}).encode(),
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=2) as response:
            result = json.load(response)
        if not result.get("ok"):
            raise ValueError("Slack rejected modal")
    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
        send_message("Could not open the join form. Please try /passoff-inperson again. "
                     "You have not joined the queue.")
        return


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
    print(json.dumps({"response_action": "update", "view": {
        "type": "modal", "title": {"type": "plain_text", "text": "Passoff queue"},
        "close": {"type": "plain_text", "text": "Done"},
        "blocks": [{"type": "section", "text": {"type": "plain_text", "text": message}}],
    }}))
