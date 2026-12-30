"""Run with: python3 -m unittest discover -s tests -t ."""

import os
import tempfile

# Must be set before anything imports bot.config, so tests never touch real data.
_private_dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ["SLACKBOT_PRIVATE_DIR"] = _private_dir.name
