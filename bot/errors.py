# Copyright 2025 Brigham Young University. All rights reserved.
"""Sorts exceptions into log categories and explains them to users without technical detail."""

import sqlite3

from bot.config import ConfigError
from bot.slack.api import SlackApiError
from bot.storage.database import SchemaError


def category_of(error: BaseException) -> str:
    if isinstance(error, SlackApiError):
        return "network" if error.network else "slack_api"
    if isinstance(error, (ConfigError, PermissionError)):
        return "configuration"
    if isinstance(error, (sqlite3.Error, SchemaError)):
        return "database"
    if isinstance(error, (TimeoutError, ConnectionError)):
        return "network"
    return "internal"


def is_database_busy(error: BaseException) -> bool:
    return isinstance(error, sqlite3.OperationalError) and "locked" in str(error)


def explain(error: BaseException) -> str:
    """A short description that is safe to show in Slack."""
    if is_database_busy(error):
        # Every change is one transaction, so a lock timeout means none of it happened.
        return "The queue is busy, so nothing was changed. Please try again in a few seconds."
    category = category_of(error)
    if category == "configuration":
        return "The bot isn't set up correctly on the server. Please ask a TA to check /errorlog."
    if category == "database":
        return "The bot had a problem with its database. Please ask a TA to check /errorlog."
    if isinstance(error, SlackApiError):
        return error.advice
    return "Something went wrong and the error was logged. Please contact a TA."
