# Copyright 2025 Brigham Young University. All rights reserved.

from typing import Any

from bot.storage.queue_db import PersistentQueue


def build_queue_string(users: list[Any]) -> str:
    return "\n".join([f"{i}) <@{user}>" for i, user in enumerate(users)])


def build_queues_string(entries: list[tuple[str, str]]) -> str:
    sections = []
    for queue_type, label in (("online", "Online"), ("inperson", "In-person")):
        users = [user for user, kind in entries if kind == queue_type]
        sections.append(f"{label} queue ({len(users)}):\n" + (build_queue_string(users) or "Empty."))
    return "\n\n".join(sections)


def total_ahead(p: PersistentQueue, user_id: str) -> int:
    users = [user for user, _ in p.get_entries()]
    return users.index(user_id) if user_id in users else 0
