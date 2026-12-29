# Copyright 2025 Brigham Young University. All rights reserved.
"""Connection and schema for db/queue.sqlite.

The production folder may be on NFS. Keep SQLite's default rollback journal there: WAL
needs shared memory, which doesn't work across machines and can corrupt the database.
"""

import os
import sqlite3

from bot.config import DB_PATH
from bot.storage.errorlog import log

# How long to wait for another request's transaction. Must stay well inside Slack's 3-second limit.
BUSY_TIMEOUT_SECONDS = 1.0

LEGACY_TA_TABLE = "tas_legacy"

QUEUE_COLUMNS = {
    "queue_type": "TEXT NOT NULL DEFAULT 'inperson' CHECK(queue_type IN ('online', 'inperson'))",
    "group_ok": "INTEGER NOT NULL DEFAULT 0 CHECK(group_ok IN (0, 1))",
    "joined_at": "INTEGER",
}


class SchemaError(Exception):
    """The database has a layout this version doesn't recognize, so it was left untouched."""


def connect() -> sqlite3.Connection:
    """Open the database, creating or upgrading it only if needed."""
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    is_new = not DB_PATH.exists()
    conn = sqlite3.connect(DB_PATH, timeout=BUSY_TIMEOUT_SECONDS)
    try:
        if is_new:
            # Lab machines are shared: allow the owner and group, not everyone.
            os.chmod(DB_PATH, 0o660)
        if pending_migrations(conn):
            migrate(conn)
    except BaseException:
        conn.close()
        raise
    return conn


def columns_of(conn: sqlite3.Connection, table: str) -> set[str]:
    """Return the table's column names, or an empty set if it doesn't exist."""
    return {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}


def pending_migrations(conn: sqlite3.Connection) -> list[str]:
    """Describe the changes migrate() would make. Only reads, so it never takes the write lock."""
    pending = []
    queue = columns_of(conn, "queue")
    if not queue:
        pending.append("create the queue table")
    elif "user" not in queue:
        raise SchemaError(f"The queue table has unexpected columns: {', '.join(sorted(queue))}")
    else:
        pending += [f"add queue.{name}" for name in QUEUE_COLUMNS if name not in queue]

    if not columns_of(conn, "consent_submissions"):
        pending.append("create the consent_submissions table")

    tas = columns_of(conn, "tas")
    if not tas:
        pending.append("create the tas table")
    elif tas == {"user"}:
        pending.append("archive the old tas table and create a new one")
    elif not {"user_id", "name"} <= tas:
        raise SchemaError(f"The tas table has unexpected columns: {', '.join(sorted(tas))}")
    return pending


def migrate(conn: sqlite3.Connection) -> None:
    """Upgrade the schema in one transaction, so a failure leaves the database as it was."""
    archived = None
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        # Another request may have finished migrating while this one waited, so every step rechecks.
        pending_migrations(conn)

        conn.execute("CREATE TABLE IF NOT EXISTS queue(user TEXT NOT NULL)")
        existing = columns_of(conn, "queue")
        for name, definition in QUEUE_COLUMNS.items():
            if name not in existing:
                # Adding columns preserves existing students and their rowid (join) order.
                conn.execute(f"ALTER TABLE queue ADD COLUMN {name} {definition}")
        conn.execute("CREATE TABLE IF NOT EXISTS consent_submissions(view_id TEXT PRIMARY KEY)")

        if columns_of(conn, "tas") == {"user"}:
            archived = LEGACY_TA_TABLE
            suffix = 2
            while columns_of(conn, archived):
                archived = f"{LEGACY_TA_TABLE}_{suffix}"
                suffix += 1
            conn.execute(f"ALTER TABLE tas RENAME TO {archived}")
        conn.execute("CREATE TABLE IF NOT EXISTS tas(user_id TEXT PRIMARY KEY, name TEXT NOT NULL)")
    if archived:
        log(f"Kept the old tas table as {archived}. It does not grant access: its entries may be "
            "out of date, so TAs are imported from ta_slack_member_ids.json instead.", "database")
