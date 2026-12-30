# Copyright 2025 Brigham Young University. All rights reserved.

from bot.config import ConfigError, TA_DICT_PATH, load_json_object
from bot.storage.database import LEGACY_TA_TABLE, columns_of, connect
from bot.storage.errorlog import log


class LastTaError(Exception):
    pass


def load_ta_file() -> dict[str, str]:
    """Read {user ID: name}, using the ID when a name is missing."""
    tas = {}
    for user_id, name in load_json_object(TA_DICT_PATH).items():
        if not user_id.strip():
            raise ConfigError(f"{TA_DICT_PATH} contains an empty member ID")
        tas[user_id] = name if isinstance(name, str) and name.strip() else user_id
    return tas


class TaList:
    """TA access, stored in the same database as the queue so concurrent edits are safe."""

    def __init__(self) -> None:
        self.conn = connect()
        # The last TA can't be removed, so an empty table means it was never set up.
        if not self.get_all():
            self._import_file()

    def __del__(self) -> None:
        if hasattr(self, "conn"):
            self.conn.close()

    def _import_file(self) -> None:
        tas = load_ta_file()
        with self.conn:
            self.conn.execute("BEGIN IMMEDIATE")
            if self.get_all():
                return  # Another request imported the file first.
            self.conn.executemany("INSERT INTO tas(user_id, name) VALUES (?, ?)", list(tas.items()))
        if columns_of(self.conn, LEGACY_TA_TABLE):
            legacy = {row[0] for row in self.conn.execute(f"SELECT user FROM {LEGACY_TA_TABLE}")}
            if skipped := sorted(legacy - tas.keys()):
                log("These users are in the old TA table but not in ta_slack_member_ids.json, so they do "
                    f"not have TA access: {', '.join(skipped)}. Use /ta add for any who should.", "database")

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
