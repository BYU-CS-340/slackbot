# Copyright 2025 Brigham Young University. All rights reserved.
"""Checks of the setup, used by preflight.py and /bottest. They never change the database.

They describe the process that runs them. From a shell that is your account; from /bottest
it is the web server's account, which can have different permissions and a different Python.
"""

import os
import platform
import sqlite3
import stat
import sys
import urllib.parse
from pathlib import Path
from typing import NamedTuple

from bot import config, deadline
from bot.config import ConfigError
from bot.slack import api
from bot.slack.notify import send_dms
from bot.storage.database import SchemaError, columns_of, pending_migrations
from bot.storage.ta_db import load_ta_file

OK, WARN, FAIL = "OK", "WARN", "FAIL"


class Check(NamedTuple):
    status: str
    name: str
    detail: str

    def __str__(self) -> str:
        return f"[{self.status}] {self.name}: {self.detail}"


def run_checks() -> list[Check]:
    checks = [Check(OK, "Python", f"{platform.python_version()} at {sys.executable}"),
              Check(OK, "SQLite", sqlite3.sqlite_version)]
    checks += check_private_dir()
    checks += check_secrets()
    checks += check_database()
    return checks


def check_private_dir() -> list[Check]:
    private_dir = config.PRIVATE_DIR
    if problem := config.private_dir_problem(private_dir):
        return [Check(FAIL, "Private folder", problem)]
    if not private_dir.is_dir():
        return [Check(FAIL, "Private folder", f"{private_dir} does not exist")]
    checks = [Check(OK, "Private folder", str(private_dir))]
    db_dir = config.DB_PATH.parent
    if not db_dir.is_dir():
        checks.append(Check(WARN, "Database folder", f"{db_dir} does not exist; the bot will try to create it"))
    elif not os.access(db_dir, os.W_OK | os.X_OK):
        checks.append(Check(FAIL, "Database folder", f"no write access to {_describe(db_dir)}"))
    else:
        checks.append(Check(OK, "Database folder", f"writable: {_describe(db_dir)}"))
    return checks


def check_secrets() -> list[Check]:
    try:
        auth = config.load_slackbot_auth()
    except ConfigError as e:
        return [Check(FAIL, "Secrets file", str(e))]
    missing = [key for key in ("SLACK_BOT_TOKEN", "SLACK_SIGNING_SECRET")
               if not isinstance(auth.get(key), str) or not auth[key].strip()]
    if missing:
        return [Check(FAIL, "Secrets file", f"missing {' and '.join(missing)}")]
    checks = [Check(OK, "Secrets file", "both keys are set")]
    if not auth["SLACK_BOT_TOKEN"].startswith("xoxb-"):
        checks.append(Check(WARN, "Bot token", "a bot token should start with xoxb-"))
    if _open_to_everyone(config.SLACKBOT_AUTHKEYS):
        checks.append(Check(WARN, "Secrets file", f"open to every user on this machine: "
                                                  f"{_describe(config.SLACKBOT_AUTHKEYS)}"))
    return checks


def check_database() -> list[Check]:
    path = config.DB_PATH
    if not path.exists():
        return [Check(WARN, "Database", f"{path} does not exist; the bot will create an empty one"),
                *_check_ta_file()]
    checks = []
    if not os.access(path, os.R_OK | os.W_OK):
        return [Check(FAIL, "Database", f"no read and write access to {_describe(path)}")]
    if _open_to_everyone(path):
        checks.append(Check(WARN, "Database", f"open to every user on this machine: {_describe(path)}"))

    conn = None
    try:
        # mode=ro guarantees that checking never changes the database.
        conn = sqlite3.connect(f"file:{urllib.parse.quote(path.resolve().as_posix())}?mode=ro", uri=True, timeout=1)
        if (result := conn.execute("PRAGMA quick_check(1)").fetchone()[0]) != "ok":
            return [*checks, Check(FAIL, "Database", f"damaged: {result}")]
        checks.append(Check(OK, "Database", _describe(path)))
        if (journal := conn.execute("PRAGMA journal_mode").fetchone()[0]) == "wal":
            checks.append(Check(WARN, "Journal mode", "wal is unsafe if this folder is on NFS; use delete"))
        else:
            checks.append(Check(OK, "Journal mode", journal))
        pending = pending_migrations(conn)
        checks.append(Check(WARN, "Schema", f"the next request will upgrade it: {'; '.join(pending)}")
                      if pending else Check(OK, "Schema", "up to date"))
        ta_count = 0
        if "user_id" in columns_of(conn, "tas"):
            ta_count = conn.execute("SELECT COUNT(*) FROM tas").fetchone()[0]
        checks += [Check(OK, "TA list", f"{ta_count} in the database")] if ta_count else _check_ta_file()
    except SchemaError as e:
        checks.append(Check(FAIL, "Schema", str(e)))
    except sqlite3.Error as e:
        checks.append(Check(FAIL, "Database", f"could not be read: {e}"))
    finally:
        if conn is not None:
            conn.close()
    return checks


def _check_ta_file() -> list[Check]:
    """The database has no TAs yet, so the file must be ready to import."""
    try:
        count = len(load_ta_file())
    except ConfigError as e:
        return [Check(FAIL, "TA list", str(e))]
    if not count:
        return [Check(FAIL, "TA list", f"{config.TA_DICT_PATH} is empty, so nobody would be a TA")]
    return [Check(OK, "TA list", f"{count} will be imported from {config.TA_DICT_PATH.name}")]


def check_slack() -> list[Check]:
    """Contacts Slack, but only to ask who the token belongs to."""
    try:
        granted = api.granted_scopes(min(api.TIMEOUT_SECONDS, deadline.remaining()))
    except api.SlackApiError as e:
        return [Check(FAIL, "Slack", f"{e}. {e.advice}")]
    except ConfigError as e:
        return [Check(FAIL, "Slack", str(e))]
    if missing := [scope for scope in api.REQUIRED_SCOPES if scope not in granted]:
        return [Check(FAIL, "Slack scopes", f"missing {', '.join(missing)}. Add them under OAuth & Permissions, "
                                            "then reinstall the app.")]
    return [Check(OK, "Slack", "the token works and has every required scope")]


def check_dm(user_id: str) -> list[Check]:
    """Send a real DM, because scopes alone don't show that Slack will deliver one."""
    report = send_dms([user_id], "This is a test from /bottest. The bot can send DMs.")
    if report.failed:
        return [Check(FAIL, "DM", report.failed[user_id])]
    if report.unconfirmed:
        return [Check(WARN, "DM", "Slack was slow, so the test DM may not have been sent; try again")]
    return [Check(OK, "DM", "sent you a test message")]


def _describe(path: Path) -> str:
    """Show who can use a path, since the web server may run as someone else."""
    try:
        info = path.stat()
    except OSError as e:
        return f"{path} ({e.strerror})"
    try:
        owner = f"{path.owner()}:{path.group()}"
    except (KeyError, NotImplementedError, OSError):
        owner = f"{info.st_uid}:{info.st_gid}"
    return f"{path} ({owner} {stat.filemode(info.st_mode)})"


def _open_to_everyone(path: Path) -> bool:
    # Windows doesn't use these permission bits.
    return os.name == "posix" and bool(path.stat().st_mode & stat.S_IRWXO)
