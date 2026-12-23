import json
import unittest

from tests.test_requests import TA, BotTestCase, run, slack_request


class TaCommandTest(BotTestCase):
    def ta(self, text="", user_id=TA):
        _, out = run(slack_request("/ta", text, user_id=user_id))
        return json.loads(out)["text"]

    def test_list_mentions_users_by_id(self):
        self.assertIn("<@UTA1> (alice)", self.ta())


if __name__ == "__main__":
    unittest.main()
