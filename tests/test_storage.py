"""Simultaneous requests, database upgrades, and the error log file."""

import json
import re
import sqlite3
import subprocess
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest import mock

from bot.config import DB_PATH, REPO_ROOT, TA_DICT_PATH
from bot.storage import database, errorlog
from bot.storage.queue_db import PersistentQueue
from bot.storage.ta_db import LastTaError, TaList
from tests.helpers import TA, BotTestCase, command_request


class ConcurrencyTest(BotTestCase):
    def test_simultaneous_next_commands_call_different_students(self):
        students = [f"U{i}" for i in range(6)]
        self.join(*students)
        # Real processes, as in production. There is no bot token, so nothing contacts Slack.
        processes = [subprocess.Popen([sys.executable, "slackbot.py"], cwd=REPO_ROOT, text=True,
                                      stdin=subprocess.PIPE, stdout=subprocess.PIPE) for _ in students]
        for process in processes:
            process.stdin.write(command_request("/next", TA))
            process.stdin.close()
        called = []
        for process in processes:
            text = json.loads(process.stdout.read())["text"]
            process.stdout.close()
            process.wait()
            called += re.findall(r"You are up <@(\w+)>", text)
        self.assertEqual(sorted(called), students)
        self.assert_queue()

    def test_simultaneous_joins_add_a_student_once(self):
        with ThreadPoolExecutor(8) as pool:
            results = list(pool.map(lambda _: PersistentQueue().add_user_to_queue("U1", "online"), range(8)))
        self.assertEqual(sorted(results, key=str), [0] + [None] * 7)
        self.assert_queue("U1")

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

    def test_nobody_can_join_between_listing_and_clearing(self):
        self.join("U1")
        queue = PersistentQueue()
        read_entries = queue.get_entries

        def join_after_read():
            entries = read_entries()
            other = sqlite3.connect(DB_PATH, timeout=0)
            self.addCleanup(other.close)
            with self.assertRaisesRegex(sqlite3.OperationalError, "locked"):
                other.execute("INSERT INTO queue (user, queue_type) VALUES ('U2', 'online')")
            return entries

        with mock.patch.object(queue, "get_entries", join_after_read):
            self.assertEqual([entry.user for entry in queue.clear_queue()], ["U1"])

    def test_locked_database_gives_a_clear_answer_and_changes_nothing(self):
        self.join("U1")
        TaList()
        blocker = sqlite3.connect(DB_PATH)
        self.addCleanup(blocker.close)
        blocker.execute("BEGIN IMMEDIATE")
        with mock.patch.object(database, "BUSY_TIMEOUT_SECONDS", 0.05):
            self.assertIn("nothing was changed", self.command("/next", TA))
            self.assertIn("<@U1>", self.command("/queue"))  # Reading doesn't need the write lock.
        blocker.rollback()
        self.assertIn("[database] [/next by UTA1]", self.error_log())
        self.assert_queue("U1")


class MigrationTest(BotTestCase):
    def execute(self, *statements):
        DB_PATH.parent.mkdir(exist_ok=True)
        conn = sqlite3.connect(DB_PATH)
        try:
            with conn:
                for statement in statements:
                    rows = conn.execute(statement).fetchall()
            return rows
        finally:
            conn.close()

    def make_old_database(self):
        self.execute("CREATE TABLE tas (user TEXT NOT NULL)",
                     "INSERT INTO tas VALUES ('UTA1'), ('UFORMER'), ('UTA1')",
                     "CREATE TABLE queue(user TEXT NOT NULL)",
                     "INSERT INTO queue VALUES ('U1'), ('U2')")

    def dump(self):
        conn = sqlite3.connect(DB_PATH)
        try:
            return list(conn.iterdump())
        finally:
            conn.close()

    def test_old_database_keeps_the_queue_but_not_old_ta_access(self):
        self.make_old_database()
        self.join("U3", queue_type="inperson")
        self.assertRegex(self.command("/queue"), r"0\) <@U1> \(join time unknown\)\n1\) <@U2> \(join time unknown\)\n"
                                                 r"2\) <@U3> \(joined ")
        self.assertIn("TA command only", self.command("/next", "UFORMER"))
        self.assertIn("You are up <@U1>", self.command("/next", TA))
        self.assertEqual(self.execute("SELECT user FROM tas_legacy"), [("UTA1",), ("UFORMER",), ("UTA1",)])
        self.assertIn("do not have TA access: UFORMER.", self.error_log())

    def test_missing_ta_file_grants_nobody_access_and_recovers(self):
        self.make_old_database()
        TA_DICT_PATH.unlink()
        self.assertIn("isn't set up correctly", self.command("/next", TA))
        self.assertIn("[configuration]", self.error_log())
        self.assert_queue("U1", "U2")
        TA_DICT_PATH.write_text(json.dumps({"UTA1": "alice", "UTA2": None}))
        self.assertEqual(TaList().get_all(), {"UTA1": "alice", "UTA2": "UTA2"})

    def test_failed_or_unknown_upgrade_changes_nothing(self):
        self.make_old_database()
        before = self.dump()
        with mock.patch.dict(database.QUEUE_COLUMNS, {"zz_broken": "NOT VALID SQL ("}):
            with self.assertRaises(sqlite3.Error):
                PersistentQueue()
        self.assertEqual(self.dump(), before)

        self.execute("DROP TABLE tas", "CREATE TABLE tas (slack_handle TEXT)")
        before = self.dump()
        with self.assertRaisesRegex(database.SchemaError, "slack_handle"):
            TaList()
        self.assertEqual(self.dump(), before)

    def test_simultaneous_first_requests_upgrade_once(self):
        self.make_old_database()
        with ThreadPoolExecutor(8) as pool:
            results = list(pool.map(lambda _: TaList().get_all(), range(16)))
        self.assertEqual(results, [{"UTA1": "alice"}] * 16)
        self.assertEqual(self.execute("SELECT name FROM sqlite_master WHERE name LIKE 'tas_legacy%'"),
                         [("tas_legacy",)])


class ErrorLogFileTest(BotTestCase):
    def test_secrets_are_redacted(self):
        errorlog.log("xoxb-12-abc 'Bearer xyz' https://hooks.slack.com/commands/T1/2/abc")
        self.assertEqual(self.error_log().count("[redacted]"), 3)
        self.assertIsNone(re.search("abc|xyz", self.error_log()))

    def test_size_is_limited(self):
        with mock.patch.object(errorlog, "MAX_LOG_BYTES", 1000):
            for i in range(100):
                errorlog.log(f"entry {i} " + "x" * 80)
        logs = errorlog.read_logs().decode()
        self.assertLess(len(logs), 2500)
        self.assertIn("entry 99 ", logs)
        self.assertNotIn("entry 5 ", logs)


if __name__ == "__main__":
    unittest.main()
