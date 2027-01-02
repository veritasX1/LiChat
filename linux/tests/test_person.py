"""From the list of a group to one person alone (b8779b32): the conversation there is, and never a second one.

    cd linux && python3 -m unittest discover -s tests
"""

import time
from unittest import mock

from test_account import Base

from lichat.notizen import NOTES


class ChatThere(Base):
    def setUp(self):
        super().setUp()
        self.erika, self.bernd, self.carla = (self.person(n) for n in ("erika", "bernd", "carla"))
        self.club = self.erika.start(["bernd", "carla"], "Verein")
        self.round()

    def round(self):
        for account in (self.bernd, self.carla, self.erika, self.bernd, self.carla):
            account.fetch()

    def test_none_yet_and_nobody_is_asked(self):
        with mock.patch.object(self.erika.server, "call", side_effect=AssertionError("gefragt")):
            self.assertIsNone(self.erika.chat_there("bernd"))
        self.assertEqual(list(self.erika.chats), [self.club])

    def test_the_one_there_is(self):
        cid = self.bernd.start(["erika"])          # empty, begun by them
        self.round()
        with mock.patch.object(self.erika.server, "call", side_effect=AssertionError("gefragt")):
            self.assertEqual(self.erika.chat_there("bernd"), cid)
            self.assertIsNone(self.erika.chat_there("carla"))
        self.assertEqual(self.erika.chat_with("bernd"), cid)

    def test_typed_names(self):
        cid = self.erika.start(["bernd"])
        for typed in (["bernd"], ["bernd", "bernd"], ["bernd", "erika"]):
            self.assertEqual(self.erika.chat_with_all(typed), cid, typed)
        both = self.erika.chat_with_all(["bernd", "carla"])
        self.assertEqual(sorted(self.erika.chats[both]["roster"]), sorted(["erika", "bernd", "carla"]))
        self.assertEqual(self.erika.chat_with_all(["erika"]), NOTES, "Notiz an mich (807d3617)")

    def test_a_group_of_two_is_no_conversation_alone(self):
        self.erika.start(["bernd"], "Zu zweit")
        self.round()
        self.assertIsNone(self.erika.chat_there("bernd"))
        self.erika.remove(self.club, ["carla"])
        self.round()
        self.assertIsNone(self.erika.chat_there("bernd"))

    def test_of_several_the_one_used_last(self):
        first, second, third = (self.erika.start(["bernd"]) for _ in range(3))
        now = time.time()
        for cid, ago in ((first, 300), (second, 100), (third, 200)):
            with mock.patch.object(time, "time", lambda: now - ago):
                self.erika.send(cid, "hier")
        self.erika._system(self.erika.chats[first], "Eine graue Zeile")
        self.erika.start(["bernd"])          # empty: the last to be taken
        self.assertEqual((self.erika.chat_there("bernd"), self.erika.chat_with("bernd")), (second, second))

    def test_archived_counts(self):
        cid = self.erika.start(["bernd"])
        self.erika.archive(cid, True)
        self.assertEqual(self.erika.chat_there("bernd"), cid)

    def test_not_one_that_is_over(self):
        for leaves in (self.erika, self.bernd):
            cid = self.erika.start(["bernd"])
            self.round()
            leaves.leave(cid)
            self.round()
            self.assertIsNone(self.erika.chat_there("bernd"), leaves.username)

    def test_a_deleted_one_goes_on(self):
        """An empty page here, and the first message goes where the other one still has the conversation."""
        cid = self.erika.start(["bernd"])
        self.erika.send(cid, "alt")
        self.erika.delete_chat(cid)
        self.assertIsNone(self.erika.chat_there("bernd"))
        self.assertEqual(self.erika.chat_with("bernd"), cid)
        self.erika.send(cid, "neu")
        self.assertEqual([m["text"] for m in self.erika.chats[cid]["messages"] if not m.get("geloescht")], ["neu"])
        self.assertIn(cid, self.erika.filtered())
        self.assertIn(cid, self.erika.filtered("geloescht"))
        self.bernd.fetch()
        self.assertEqual([m["text"] for m in self.bernd.chats[cid]["messages"]], ["alt", "neu"])
        self.assertEqual(len(self.bernd.visible_chats()), 2)


if __name__ == "__main__":
    import unittest
    unittest.main()
