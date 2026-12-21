import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from bot import config


class FindPrivateDirTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.group = Path(tmp.name)
        self.repo = self.group / "public_html" / "slack"
        self.repo.mkdir(parents=True)
        for patcher in (mock.patch.object(config, "REPO_ROOT", self.repo),
                        mock.patch.dict(os.environ)):
            patcher.start()
            self.addCleanup(patcher.stop)
        os.environ.pop("SLACKBOT_PRIVATE_DIR", None)

    def test_falls_back_to_repo(self):
        self.assertEqual(config.find_private_dir(), self.repo)

    def test_prefers_folder_outside_web_root(self):
        private = self.group / "slackbot-private"
        private.mkdir()
        self.assertEqual(config.find_private_dir(), private)

    def test_environment_override_wins(self):
        (self.group / "slackbot-private").mkdir()
        os.environ["SLACKBOT_PRIVATE_DIR"] = "/elsewhere"
        self.assertEqual(config.find_private_dir(), Path("/elsewhere"))


if __name__ == "__main__":
    unittest.main()
