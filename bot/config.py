# Copyright 2025 Brigham Young University. All rights reserved.

import json
import os
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent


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


PRIVATE_DIR = find_private_dir()
TA_DICT_PATH = PRIVATE_DIR / "secrets" / "ta_slack_member_ids.json"
SLACKBOT_AUTHKEYS = PRIVATE_DIR / "secrets" / "slackbot_authkeys.json"
# The db/ folder must be writable by the web server user.
DB_PATH = PRIVATE_DIR / "db" / "queue.sqlite"
ERROR_LOG_PATH = PRIVATE_DIR / "db" / "error.log"


def load_slackbot_auth() -> dict[str, str]:
    try:
        with SLACKBOT_AUTHKEYS.open("r") as f:
            slackbot_auth = json.load(f)
    except FileNotFoundError as e:
        raise FileNotFoundError("The provided file was not found.") from e

    return slackbot_auth
