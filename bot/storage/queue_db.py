# Copyright 2025 Brigham Young University. All rights reserved.

import time
from typing import Any, NamedTuple

from bot.storage.database import connect


class IndividualPassoffRequired(Exception):
    pass


class Entry(NamedTuple):
    user: str
    queue_type: str
    joined_at: int | None  # Unix time; None if they joined before join times were recorded.


class PersistentQueue:
    QUEUE_TYPES = ("online", "inperson")

    def __init__(self) -> None:
        self.conn = connect()
        self.cursor = self.conn.cursor()

    def __del__(self) -> None:
        if hasattr(self, "conn"):
            self.conn.close()

    def get_entries(self, queue_type: str | None = None) -> list[Entry]:
        if queue_type is None:
            self.cursor.execute("SELECT user, queue_type, joined_at FROM queue ORDER BY rowid")
        else:
            self.cursor.execute(
                "SELECT user, queue_type, joined_at FROM queue WHERE queue_type = ? ORDER BY rowid",
                [queue_type],
            )
        return [Entry(*row) for row in self.cursor.fetchall()]

    def get_users_in_queue(self, queue_type: str | None = None) -> list[str]:
        return [entry.user for entry in self.get_entries(queue_type)]

    def get_postion_in_queue(self, user_id: str, queue_type: str | None = None) -> int | None:
        users = self.get_users_in_queue(queue_type)
        return users.index(user_id) if user_id in users else None

    def get_num_users_in_queue(self, queue_type: str | None = None) -> int:
        return len(self.get_users_in_queue(queue_type))

    def is_user_in_queue(self, user_id: str) -> bool:
        return user_id in self.get_users_in_queue()

    def add_user_to_queue(self, user_id: str, queue_type: str = "inperson",
                          group_ok: bool = False, view_id: str | None = None) -> int | None:
        if queue_type not in self.QUEUE_TYPES:
            raise ValueError(f"Unknown queue: {queue_type}")
        with self.conn:
            self.cursor.execute("BEGIN IMMEDIATE")
            if view_id is not None:
                self.cursor.execute(
                    "INSERT OR IGNORE INTO consent_submissions(view_id) VALUES (?)", [view_id]
                )
                if self.cursor.rowcount == 0:
                    return None
            if self.is_user_in_queue(user_id):
                return None
            self.cursor.execute(
                "INSERT INTO queue (user, queue_type, group_ok, joined_at) VALUES (?, ?, ?, ?)",
                [user_id, queue_type, int(group_ok and queue_type == "inperson"), int(time.time())]
            )
            return self.get_postion_in_queue(user_id, queue_type)

    def remove_user_from_queue(self, user_id: str) -> bool:
        """Return False if the user wasn't in a queue, for example because a TA just called them."""
        with self.conn:
            self.cursor.execute("DELETE FROM queue WHERE user = ?", [user_id])
            return self.cursor.rowcount > 0

    def clear_queue(self) -> list[Entry]:
        """Empty both queues and return exactly the entries that were removed."""
        with self.conn:
            self.cursor.execute("BEGIN IMMEDIATE")
            entries = self.get_entries()
            self.cursor.execute("DELETE FROM queue")
            return entries

    def next_entry(self, queue_type: str | None = None) -> Entry | None:
        # rowid orders all joins, including ties in wall-clock time. Taking the
        # oldest entry and removing it must be atomic across concurrent TAs.
        with self.conn:
            self.cursor.execute("BEGIN IMMEDIATE")
            entries = self.get_entries(queue_type)
            if not entries:
                return None
            first = entries[0]
            self.cursor.execute("DELETE FROM queue WHERE user = ?", [first.user])
            return first

    def next(self, queue_type: str | None = None) -> str | None:
        entry = self.next_entry(queue_type)
        return entry.user if entry else None

    def next_group(self, count: int) -> list[str]:
        if type(count) is not int or not 1 <= count <= 5:
            raise ValueError("Group size must be a whole number from 1 to 5")
        with self.conn:
            self.cursor.execute("BEGIN IMMEDIATE")
            entries = self.cursor.execute(
                "SELECT user, group_ok FROM queue WHERE queue_type = 'inperson' ORDER BY rowid"
            ).fetchall()
            if entries and not entries[0][1]:
                raise IndividualPassoffRequired(entries[0][0])
            users: list[Any] = []
            for user, group_ok in entries:
                # Never let a group overtake someone waiting for individual help.
                if not group_ok or len(users) == count:
                    break
                users.append(user)
            self.cursor.executemany(
                "DELETE FROM queue WHERE user = ? AND queue_type = 'inperson'",
                [(user,) for user in users],
            )
            return users
