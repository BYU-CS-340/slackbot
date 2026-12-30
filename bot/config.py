# Copyright 2025 Brigham Young University. All rights reserved.

import json
import os
from pathlib import Path
from typing import Any
REPO_ROOT = Path(__file__).resolve().parent.parent
WEB_ROOT_NAME = "public_html"


class ConfigError(Exception):
    """The server is set up incorrectly. Messages never include secret values."""


def find_private_dir() -> Path:
    """Return the folder that holds secrets/ and db/.

    The repo is deployed inside public_html, where the web server could serve those
    folders to anyone. Prefer a slackbot-private/ folder beside public_html, and use
    the repo itself only if that folder doesn't exist.
    """
    override = os.environ.get("SLACKBOT_PRIVATE_DIR")
    if override:
        return Path(override)
    outside_web_root = REPO_ROOT.parent.parent / "slackbot-private"
    return outside_web_root if outside_web_root.is_dir() else REPO_ROOT


def private_dir_problem(private_dir: Path) -> str | None:
    """Explain why a folder is unsafe for secrets/ and db/, or return None if it is fine."""
    if WEB_ROOT_NAME in private_dir.resolve().parts:
        return (f"secrets/ and db/ would be inside {WEB_ROOT_NAME}, where anyone could download them. "
                f"Create {REPO_ROOT.parent.parent / 'slackbot-private'} and move both folders there, "
                "or set SLACKBOT_PRIVATE_DIR.")
    return None


PRIVATE_DIR = find_private_dir()
TA_DICT_PATH = PRIVATE_DIR / "secrets" / "ta_slack_member_ids.json"
SLACKBOT_AUTHKEYS = PRIVATE_DIR / "secrets" / "slackbot_authkeys.json"
# The db/ folder must be writable by the web server user.
DB_PATH = PRIVATE_DIR / "db" / "queue.sqlite"
ERROR_LOG_PATH = PRIVATE_DIR / "db" / "error.log"


def load_json_object(path: Path) -> dict[str, Any]:
    try:
        with path.open("r", encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError as e:
        raise ConfigError(f"{path} does not exist") from e
    except OSError as e:
        raise ConfigError(f"{path} could not be read: {e.strerror}") from e
    except ValueError as e:
        raise ConfigError(f"{path} is not valid JSON") from e
    if not isinstance(data, dict):
        raise ConfigError(f"{path} must contain a JSON object")
    return data


def load_slackbot_auth() -> dict[str, Any]:
    return load_json_object(SLACKBOT_AUTHKEYS)
