# Copyright 2025 Brigham Young University. All rights reserved.

from datetime import datetime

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


def total_ahead(p: PersistentQueue, user_id: str) -> int:
    users = p.get_users_in_queue()
    return users.index(user_id) if user_id in users else 0
