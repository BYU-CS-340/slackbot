import json
import sqlite3
import unittest
from unittest import mock

from bot.config import DB_PATH
from bot.storage.queue_db import PersistentQueue
from tests.test_requests import TA, BotTestCase, run, slack_request


class ClearQueueTest(BotTestCase):
    def test_returns_removed_entries_in_order(self):
        queue = PersistentQueue()
        queue.add_user_to_queue("U1", "online")
        queue.add_user_to_queue("U2", "inperson")
        self.assertEqual([entry[:2] for entry in queue.clear_queue()], [("U1", "online"), ("U2", "inperson")])
        self.assertEqual(queue.clear_queue(), [])

    def test_nobody_can_join_between_listing_and_clearing(self):
        queue = PersistentQueue()
        queue.add_user_to_queue("U1", "online")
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

    def test_close_and_clear_commands_announce_everyone_removed(self):
        for command in ("/closequeue", "/clearqueue"):
            with self.subTest(command=command):
                PersistentQueue().add_user_to_queue("U1", "online")
                _, out = run(slack_request(command, user_id=TA))
                self.assertIn("<@U1>", json.loads(out)["text"])
                self.assertEqual(PersistentQueue().get_entries(), [])


class JoinTimeTest(BotTestCase):
    def test_queue_and_close_show_join_times(self):
        with mock.patch("bot.storage.queue_db.time.time", return_value=1766500000.9):
            PersistentQueue().add_user_to_queue("U1", "online")
        for command in ("/queue", "/closequeue"):
            with self.subTest(command=command):
                _, out = run(slack_request(command, user_id=TA))
                self.assertIn("0) <@U1> (joined <!date^1766500000^{date_short_pretty} at {time}|",
                              json.loads(out)["text"])

    def test_existing_database_is_upgraded_in_order(self):
        DB_PATH.parent.mkdir(exist_ok=True)
        old = sqlite3.connect(DB_PATH)
        old.execute("CREATE TABLE queue(user TEXT NOT NULL, queue_type TEXT NOT NULL DEFAULT 'inperson', "
                    "group_ok INTEGER NOT NULL DEFAULT 0)")
        old.execute("INSERT INTO queue VALUES ('UOLD', 'inperson', 1)")
        old.commit()
        old.close()
        PersistentQueue().add_user_to_queue("UNEW", "inperson")
        self.assertEqual(PersistentQueue().get_users_in_queue(), ["UOLD", "UNEW"])
        _, out = run(slack_request("/queue"))
        self.assertIn("0) <@UOLD> (join time unknown)\n1) <@UNEW> (joined <!date^", json.loads(out)["text"])


if __name__ == "__main__":
    unittest.main()
