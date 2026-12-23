# Copyright 2025 Brigham Young University. All rights reserved.

import json

from bot.config import TA_DICT_PATH
from bot.storage.queue_db import PersistentQueue


class LastTaError(Exception):
    pass


class TaList:
    """TA access, stored in the same database as the queue so concurrent edits are safe."""

    def __init__(self) -> None:
        self.db = PersistentQueue()  # Owns the connection; closes it when garbage-collected.
        self.conn = self.db.conn
        with self.conn:
            self.conn.execute("BEGIN IMMEDIATE")
            self.conn.execute("CREATE TABLE IF NOT EXISTS tas(user_id TEXT PRIMARY KEY, name TEXT NOT NULL)")
            # The last TA can't be removed, so an empty table means it was never set up.
            if not self.get_all():
                self._import_json()

    def _import_json(self) -> None:
        with TA_DICT_PATH.open("r") as f:
            tas = json.load(f)
        self.conn.executemany("INSERT INTO tas(user_id, name) VALUES (?, ?)", list(tas.items()))

    def get_all(self) -> dict[str, str]:
        """Return {user ID: name} in the order TAs were added."""
        return dict(self.conn.execute("SELECT user_id, name FROM tas ORDER BY rowid").fetchall())

    def add(self, user_id: str, name: str) -> bool:
        """Return False if the user was already a TA."""
        with self.conn:
            cursor = self.conn.execute(
                "INSERT OR IGNORE INTO tas(user_id, name) VALUES (?, ?)", [user_id, name]
            )
            return cursor.rowcount == 1

    def remove(self, user_id: str) -> bool:
        """Return False if the user wasn't a TA. Raise LastTaError rather than remove the only one."""
        with self.conn:
            self.conn.execute("BEGIN IMMEDIATE")
            tas = self.get_all()
            if user_id not in tas:
                return False
            if len(tas) == 1:
                raise LastTaError
            self.conn.execute("DELETE FROM tas WHERE user_id = ?", [user_id])
            return True
