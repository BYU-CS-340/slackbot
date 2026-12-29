# Copyright 2025 Brigham Young University. All rights reserved.

from datetime import datetime

from bot.slack.notify import DmReport
from bot.storage.queue_db import Entry, PersistentQueue


def format_join_time(joined_at: int | None) -> str:
    if joined_at is None:
        return "join time unknown"
    # Slack shows this in each reader's own time zone. The text after | is only a fallback.
    fallback = datetime.fromtimestamp(joined_at).astimezone().strftime("%Y-%m-%d %H:%M %z")
    return f"joined <!date^{joined_at}^{{date_short_pretty}} at {{time}}|{fallback}>"


def build_queue_string(entries: list[Entry]) -> str:
    return "\n".join([f"{i}) <@{entry.user}> ({format_join_time(entry.joined_at)})"
                      for i, entry in enumerate(entries)])


def build_queues_string(entries: list[Entry]) -> str:
    sections = []
    for queue_type, label in (("online", "Online"), ("inperson", "In-person")):
        in_queue = [entry for entry in entries if entry.queue_type == queue_type]
        sections.append(f"{label} queue ({len(in_queue)}):\n" + (build_queue_string(in_queue) or "Empty."))
    return "\n\n".join(sections)


def build_mentions(users: list[str]) -> str:
    return ", ".join(f"<@{user}>" for user in users)


def build_dm_warning(report: DmReport, ta_id: str) -> str:
    """Tell the TA who may not know they were called. Empty if every DM was delivered."""
    lines = []
    if report.failed:
        reasons = " ".join(dict.fromkeys(report.failed.values()))
        lines.append(f"I couldn't DM {build_mentions(list(report.failed))}. {reasons}")
    if report.unconfirmed:
        lines.append(f"I couldn't confirm that my DM reached {build_mentions(report.unconfirmed)}.")
    if not lines:
        return ""
    return f"\n\n:warning: <@{ta_id}>, please make sure they saw this message. " + " ".join(lines)


def total_ahead(p: PersistentQueue, user_id: str) -> int:
    users = p.get_users_in_queue()
    return users.index(user_id) if user_id in users else 0
