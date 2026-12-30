import json
import re
import sqlite3
import subprocess
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest import mock

from bot.config import DB_PATH, REPO_ROOT
from bot.storage import database
from bot.storage.queue_db import PersistentQueue
from bot.storage.ta_db import LastTaError, TaList
from tests.test_requests import TA, BotTestCase, run, slack_request


class ConcurrencyTest(BotTestCase):
    def test_simultaneous_next_commands_call_different_students(self):
        students = [f"U{i}" for i in range(6)]
        for student in students:
            PersistentQueue().add_user_to_queue(student, "online")
        # Real processes, as in production. There is no bot token, so nothing contacts Slack.
        processes = [subprocess.Popen([sys.executable, "slackbot.py"], cwd=REPO_ROOT, text=True,
                                      stdin=subprocess.PIPE, stdout=subprocess.PIPE) for _ in students]
        for process in processes:
            process.stdin.write(slack_request("/next", user_id=TA))
            process.stdin.close()
        called = []
        for process in processes:
            text = json.loads(process.stdout.read())["text"]
            process.stdout.close()
            process.wait()
            called += re.findall(r"You are up <@(\w+)>", text)
        self.assertEqual(sorted(called), students)
        self.assertEqual(PersistentQueue().get_users_in_queue(), [])

    def test_simultaneous_joins_add_a_student_once(self):
        with ThreadPoolExecutor(8) as pool:
            results = list(pool.map(lambda _: PersistentQueue().add_user_to_queue("U1", "online"), range(8)))
        self.assertEqual(sorted(results, key=str), [0] + [None] * 7)
        self.assertEqual(PersistentQueue().get_users_in_queue(), ["U1"])

    def test_simultaneous_removals_leave_one_ta(self):
        TaList().add("UTA2", "bob")

        def remove(user_id):
            try:
                return TaList().remove(user_id)
            except LastTaError:
                return "last"

        with ThreadPoolExecutor(2) as pool:
            self.assertCountEqual(pool.map(remove, ["UTA1", "UTA2"]), [True, "last"])
        self.assertEqual(len(TaList().get_all()), 1)

    def test_locked_database_gives_a_clear_answer_and_changes_nothing(self):
        PersistentQueue().add_user_to_queue("U1", "online")
        TaList()
        blocker = sqlite3.connect(DB_PATH)
        self.addCleanup(blocker.close)
        blocker.execute("BEGIN IMMEDIATE")
        with mock.patch.object(database, "BUSY_TIMEOUT_SECONDS", 0.05):
            _, out = run(slack_request("/next", user_id=TA))
            # Reading doesn't need the write lock.
            _, queue = run(slack_request("/queue"))
        blocker.rollback()
        self.assertIn("nothing was changed", json.loads(out)["text"])
        self.assertIn("[database] [/next by UTA1]", self.error_log())
        self.assertIn("<@U1>", json.loads(queue)["text"])
        self.assertEqual(PersistentQueue().get_users_in_queue(), ["U1"])

    def test_nevermind_after_being_called_does_not_claim_success(self):
        _, out = run(slack_request("/nevermind"))
        self.assertIn("Couldn't remove", json.loads(out)["text"])


if __name__ == "__main__":
    unittest.main()
