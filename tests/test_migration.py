import json
import sqlite3
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest import mock

from bot.config import DB_PATH, TA_DICT_PATH
from bot.storage import database
from bot.storage.queue_db import PersistentQueue
from bot.storage.ta_db import TaList
from tests.test_requests import TA, BotTestCase, run, slack_request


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

    def make_production_database(self):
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

    def test_production_error_is_fixed(self):
        self.make_production_database()
        _, out = run(slack_request("/next", user_id=TA))
        self.assertIn("You are up <@U1>", json.loads(out)["text"])
        self.assertNotIn("no such column", self.error_log())

    def test_old_rows_are_kept_but_grant_no_access(self):
        self.make_production_database()
        self.assertEqual(TaList().get_all(), {"UTA1": "alice"})
        self.assertEqual(self.execute("SELECT user FROM tas_legacy"), [("UTA1",), ("UFORMER",), ("UTA1",)])
        self.assertIn("do not have TA access: UFORMER.", self.error_log())
        _, out = run(slack_request("/next", user_id="UFORMER"))
        self.assertIn("TA command only", json.loads(out)["text"])

    def test_migration_is_idempotent(self):
        self.make_production_database()
        TaList()
        before = self.dump()
        TaList()
        PersistentQueue()
        self.assertEqual(self.dump(), before)

    def test_manually_fixed_database_is_unchanged(self):
        self.make_production_database()
        self.execute("ALTER TABLE tas RENAME TO tas_old")
        TaList().add("UTA2", "bob")
        before = self.dump()
        self.assertEqual(TaList().get_all(), {"UTA1": "alice", "UTA2": "bob"})
        self.assertEqual(self.dump(), before)
        self.assertEqual(len(self.execute("SELECT * FROM tas_old")), 3)

    def test_existing_archive_is_not_overwritten(self):
        self.make_production_database()
        self.execute("CREATE TABLE tas_legacy (user TEXT NOT NULL)")
        TaList()
        self.assertEqual(len(self.execute("SELECT * FROM tas_legacy_2")), 3)

    def test_missing_names_use_the_member_id(self):
        TA_DICT_PATH.write_text(json.dumps({"UTA1": None, "UTA2": " ", "UTA3": "carol"}))
        self.assertEqual(TaList().get_all(), {"UTA1": "UTA1", "UTA2": "UTA2", "UTA3": "carol"})

    def test_missing_ta_file_grants_nobody_access_and_recovers(self):
        self.make_production_database()
        TA_DICT_PATH.unlink()
        _, out = run(slack_request("/next", user_id="UTA1"))
        self.assertIn("isn't set up correctly", json.loads(out)["text"])
        self.assertIn("[configuration]", self.error_log())
        self.assertEqual(PersistentQueue().get_users_in_queue(), ["U1", "U2"])
        TA_DICT_PATH.write_text(json.dumps({"UTA1": "alice"}))
        self.assertEqual(TaList().get_all(), {"UTA1": "alice"})

    def test_failed_migration_changes_nothing(self):
        self.make_production_database()
        before = self.dump()
        with mock.patch.dict(database.QUEUE_COLUMNS, {"zz_broken": "NOT VALID SQL ("}):
            with self.assertRaises(sqlite3.Error):
                PersistentQueue()
        self.assertEqual(self.dump(), before)

    def test_unknown_layout_is_left_alone(self):
        self.execute("CREATE TABLE tas (slack_handle TEXT)")
        before = self.dump()
        with self.assertRaisesRegex(database.SchemaError, "slack_handle"):
            TaList()
        self.assertEqual(self.dump(), before)

    def test_simultaneous_first_requests_migrate_once(self):
        self.make_production_database()
        with ThreadPoolExecutor(8) as pool:
            results = list(pool.map(lambda _: TaList().get_all(), range(16)))
        self.assertEqual(results, [{"UTA1": "alice"}] * 16)
        self.assertEqual(self.execute("SELECT name FROM sqlite_master WHERE name LIKE 'tas_legacy%'"),
                         [("tas_legacy",)])

    def test_up_to_date_database_is_not_migrated_again(self):
        PersistentQueue()
        with mock.patch.object(database, "migrate") as migrate:
            PersistentQueue()
        migrate.assert_not_called()


if __name__ == "__main__":
    unittest.main()
