import json
import unittest

from bot.config import TA_DICT_PATH
from tests.test_requests import TA, BotTestCase, run, slack_request


class TaCommandTest(BotTestCase):
    def ta(self, text="", user_id=TA):
        _, out = run(slack_request("/ta", text, user_id=user_id))
        return json.loads(out)["text"]

    def test_list_mentions_users_by_id(self):
        self.assertIn("<@UTA1> (alice)", self.ta())

    def test_add_and_remove(self):
        self.assertIn("TA command only", self.ta(user_id="UTA2"))
        self.assertIn("Updated", self.ta("add <@UTA2|bob>"))
        self.assertIn("already a TA", self.ta("add <@UTA2|bob>"))
        self.assertIn("<@UTA2> (bob)", self.ta(user_id="UTA2"))
        self.assertIn("Updated", self.ta("rmv <@UTA2|bob>"))
        self.assertIn("not currently a TA", self.ta("rmv <@UTA2|bob>"))
        self.assertIn("TA command only", self.ta(user_id="UTA2"))

    def test_last_ta_cannot_be_removed(self):
        self.assertIn("only TA", self.ta("rmv <@UTA1|alice>"))
        self.assertIn("<@UTA1>", self.ta())

    def test_json_file_is_only_read_once(self):
        self.ta("add <@UTA2|bob>")
        self.ta("rmv <@UTA1|alice>", user_id="UTA2")
        # UTA1 is still in the JSON file, which must not restore their access.
        self.assertIn("TA command only", self.ta())
        TA_DICT_PATH.write_text("corrupt")
        self.assertIn("<@UTA2>", self.ta(user_id="UTA2"))


if __name__ == "__main__":
    unittest.main()
