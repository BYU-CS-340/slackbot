# Copyright 2025 Brigham Young University. All rights reserved.

import json
from pathlib import Path

# Paths are relative to the working directory, which index.php sets to this repo's root.
TA_DICT_PATH = Path("./secrets/ta_slack_member_ids.json")
SLACKBOT_AUTHKEYS = Path("./secrets/slackbot_authkeys.json")
# The db/ folder must be writable by the web server user.
DB_PATH = "./db/queue.sqlite"
ERROR_LOG_PATH = Path("./db/error.log")


def load_slackbot_auth() -> dict[str, str]:
    try:
        with SLACKBOT_AUTHKEYS.open("r") as f:
            slackbot_auth = json.load(f)
    except FileNotFoundError as e:
        raise FileNotFoundError("The provided file was not found.") from e

    return slackbot_auth
