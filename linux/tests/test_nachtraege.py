"""Called back, corrected, a reaction: the others hear of it, however the connection was at that moment (nachtraege.py, 4332da11).

    cd linux && python3 -m unittest discover -s tests
"""

import time
from unittest import mock

import test_ablage
from test_account import Base
from lichat.account import NO_WAY, Account, LiChatError


class Addenda(Base):
    hold, beside, copy = (getattr(test_ablage.Laid, name) for name in ("hold", "beside", "copy"))

    def setUp(self):
        super().setUp()
        self.erika, self.bernd = self.person("erika"), self.person("bernd")
        self.cid = self.erika.start(["bernd"])
        for account in (self.bernd, self.erika, self.bernd):
            account.fetch()
        self.mids = {}
        for text in ("eins", "zwei", "drei"):
            self.erika.send(self.cid, text)
            self.mids[text] = self.erika.chats[self.cid]["messages"][-1]["mid"]
        self.bernd.fetch()

    def off(self, account, lost=False):
        """Until the returned function is called, nothing gets to the server – [lost]: it does, but no answer comes back."""
        real = account.server.call

        def call(method, path, *args, **more):
            if lost and path == "/v1/messages":
                real(method, path, *args, **more)
            raise LiChatError(NO_WAY)
        patch = mock.patch.object(account.server, "call", call)
        patch.start()
        self.addCleanup(mock.patch.stopall)
        return patch.stop

    def change(self, account=None):
        """All three without the connection → they say so."""
        for how, *what in (("unsend", self.mids["eins"]), ("edit", self.mids["zwei"], "NEU"), ("react", self.mids["drei"], "👍")):
            with self.assertRaises(LiChatError) as caught:
                getattr(account or self.erika, how)(self.cid, *what)
            self.assertEqual(str(caught.exception), "Das ist noch nicht bei den anderen. LiChat versucht es weiter.")

    def at(self, account, text):
        return account.find_message(self.cid, self.mids[text])

    def changed(self, account):
        one, two, three = (self.at(account, t) for t in ("eins", "zwei", "drei"))
        return bool(one.get("zurueckgerufen")), two["text"], len(two.get("bearbeitet") or []), three.get("reaktionen") or {}

    DONE = (True, "NEU", 1, {"erika": "👍"})

    def test_when_the_server_is_back(self):
        back = self.off(self.erika)
        self.change()
        self.assertEqual([self.erika.still_here(self.cid, self.mids[t]) for t in ("eins", "zwei", "drei")], [{"zurueckrufen"}, {"bearbeiten"}, {"reaktion"}])
        back()
        self.assertEqual(self.erika.resend_failed(), 3)
        self.bernd.fetch()
        self.assertEqual((self.changed(self.erika), self.changed(self.bernd)), (self.DONE, self.DONE))
        self.assertNotIn("nachtraege", self.erika.profiles)
        self.assertEqual(self.erika.resend_failed(), 0)

    def test_after_a_new_start(self):
        self.off(self.erika)
        self.change()
        again = Account(self.erika.folder)
        self.assertEqual(again.resend_failed(), 3)
        self.bernd.fetch()
        self.assertEqual(self.changed(self.bernd), self.DONE)

    def test_kept_together_with_the_change(self):
        """The computer goes off while the word is on its way."""
        began, go = self.hold(self.erika, "POST", "/v1/messages")
        calling = self.beside(lambda: self.erika.unsend(self.cid, self.mids["eins"]))
        self.assertTrue(began.wait(10))
        there = self.copy(self.erika)
        self.assertTrue(self.at(there, "eins")["zurueckgerufen"])
        self.assertEqual(there.still_here(self.cid, self.mids["eins"]), {"zurueckrufen"})
        go.set()
        calling.join(20)
        self.assertNotIn("nachtraege", self.erika.profiles)

    def test_only_the_answer_was_lost(self):
        back = self.off(self.erika, lost=True)
        self.change()
        back()
        self.assertEqual(self.erika.resend_failed(), 3)
        self.bernd.fetch()
        self.assertEqual(self.changed(self.bernd), self.DONE)

    def test_the_last_word_counts(self):
        back = self.off(self.erika)
        for how, *what in (("edit", "eins", "A"), ("react", "eins", "👍"), ("unsend", "eins"), ("edit", "zwei", "A"), ("edit", "zwei", "B"),
                           ("react", "drei", "👍"), ("react", "drei", "❤️"), ("react", "zwei", "👍"), ("react", "zwei", "")):
            with self.assertRaises(LiChatError):
                getattr(self.erika, how)(self.cid, self.mids[what[0]], *what[1:])
        self.assertEqual([e["nachricht"]["t"] for e in self.erika.profiles["nachtraege"]], ["zurueckrufen", "bearbeiten", "bearbeiten", "reaktion", "reaktion"])
        back()
        self.erika.resend_failed()
        self.bernd.fetch()
        self.assertEqual(self.changed(self.bernd), (True, "B", 2, {"erika": "❤️"}))
        self.assertFalse(self.at(self.bernd, "zwei").get("reaktionen"))

    def test_hours_later_it_still_counts(self):
        back = self.off(self.erika)
        self.change()
        back()
        now = time.time() + 3 * 86400
        with mock.patch.object(time, "time", lambda: now):
            self.erika.resend_failed()
            self.bernd.fetch()
        self.assertEqual(self.changed(self.bernd), self.DONE)

    def test_a_message_that_is_not_out_yet(self):
        back = self.off(self.erika)
        with self.assertRaises(LiChatError):
            self.erika.send(self.cid, "vier")
        self.mids["vier"] = self.erika.chats[self.cid]["messages"][-1]["mid"]
        self.erika.edit(self.cid, self.mids["vier"], "FÜNF")                      # waits behind it: nothing went wrong
        self.assertEqual(self.erika.still_here(self.cid, self.mids["vier"]), {"bearbeiten"})
        with self.assertRaises(LiChatError):
            self.erika.react(self.cid, self.mids["drei"], "👍")                    # goes past it
        back()
        self.erika.resend_failed()
        self.bernd.fetch()
        self.assertEqual((self.at(self.bernd, "vier")["text"], self.at(self.bernd, "vier").get("bearbeitet")), ("FÜNF", None))
        self.assertNotIn("nachtraege", self.erika.profiles)

    def test_called_back_while_it_is_on_its_way(self):
        """It waits for just this message, and goes out as soon as that ended."""
        began, go = self.hold(self.erika, "POST", "/v1/messages")
        sending = self.beside(lambda: self.erika.send(self.cid, "vier"))
        self.assertTrue(began.wait(10))
        self.mids["vier"] = self.erika.chats[self.cid]["messages"][-1]["mid"]
        self.erika.unsend(self.cid, self.mids["vier"])
        self.assertEqual(self.copy(self.erika).still_here(self.cid, self.mids["vier"]), {"zurueckrufen"})
        go.set()
        sending.join(20)
        self.assertNotIn("nachtraege", self.erika.profiles)
        self.bernd.fetch()
        self.assertTrue(self.at(self.bernd, "vier")["zurueckgerufen"])

    def test_called_back_elsewhere_after_a_long_way(self):
        """By another device of mine, while it was on its way here for longer than the two minutes."""
        began, go = self.hold(self.erika, "POST", "/v1/messages")
        sending = self.beside(lambda: self.erika.send(self.cid, "vier"))
        self.assertTrue(began.wait(10))
        message = self.erika.chats[self.cid]["messages"][-1]
        self.mids["vier"] = message["mid"]
        with self.erika.lock:
            self.erika._apply_unsend(self.erika.chats[self.cid], message)
            self.erika.save()
        now = time.time() + 600
        with mock.patch.object(time, "time", lambda: now):
            go.set()
            sending.join(20)
        self.bernd.fetch()
        self.assertTrue(self.at(self.bernd, "vier").get("zurueckgerufen"))

    def test_a_no_stays_and_holds_up_nobody(self):
        self.person("carla")
        other = self.erika.start(["carla"])
        self.erika.send(other, "hier")
        mid, real = self.erika.chats[other]["messages"][-1]["mid"], Account._group_message

        def refuse(account, cid, payload, *args, **more):
            if cid == self.cid:
                raise LiChatError("Server: nein (403)", status=403)
            return real(account, cid, payload, *args, **more)
        with mock.patch.object(Account, "_group_message", refuse):
            with self.assertRaises(LiChatError):
                self.erika.unsend(self.cid, self.mids["eins"])
            self.erika.edit(other, mid, "dort")
            self.assertEqual(self.erika.still_here(self.cid, self.mids["eins"]), {"zurueckrufen"})
            self.assertFalse(self.erika.still_here(other, mid))
        self.erika.resend_failed()
        self.bernd.fetch()
        self.assertTrue(self.at(self.bernd, "eins")["zurueckgerufen"])

    def test_tried_again_less_and_less_often(self):
        self.off(self.erika)
        self.change()
        tries, real = [], Account._send_addenda
        with mock.patch.object(Account, "_send_addenda", lambda a, *args: tries.append(now) or real(a, *args)):
            start = int(time.time())
            for now in range(start, start + 7200, 15):
                self.erika.resend_now(now)
        self.assertEqual([t - start for t in tries], [0, 15, 75, 375, 1275])

    def test_out_of_the_conversation(self):
        """Refused before anything changes; what waited stays and is not tried."""
        back = self.off(self.erika)
        with self.assertRaises(LiChatError):
            self.erika.edit(self.cid, self.mids["zwei"], "NEU")
        back()
        self.erika.chats[self.cid]["removed"] = "bernd"
        for how, *what in (("unsend", self.mids["eins"]), ("edit", self.mids["drei"], "X"), ("react", self.mids["drei"], "👍")):
            with self.assertRaisesRegex(LiChatError, "entfernt"):
                getattr(self.erika, how)(self.cid, *what)
        self.assertEqual(self.changed(self.erika), (False, "NEU", 1, {}))
        self.assertEqual((self.erika.resend_failed(), len(self.erika.profiles["nachtraege"])), (0, 1))

    def test_what_is_over_is_struck_out(self):
        back = self.off(self.erika)
        self.change()
        with self.assertRaises(LiChatError):
            self.erika.edit(self.cid, self.mids["drei"], "SPÄTER")
        self.at(self.erika, "zwei")["text"] = "von einem älteren LiChat noch einmal bearbeitet"
        self.erika._apply_unsend(self.erika.chats[self.cid], self.at(self.erika, "drei"))         # by another device of mine
        back()
        self.assertEqual(self.erika.resend_failed(), 1)
        self.assertNotIn("nachtraege", self.erika.profiles)
        self.bernd.fetch()
        self.assertEqual(self.changed(self.bernd), (True, "zwei", 0, {}))
        self.assertEqual(self.at(self.bernd, "drei")["text"], "drei")

    def test_the_same_words_are_no_correction(self):
        self.erika.edit(self.cid, self.mids["zwei"], " zwei ")
        self.assertNotIn("bearbeitet", self.at(self.erika, "zwei"))
        self.assertNotIn("nachtraege", self.erika.profiles)

    def test_planned_needs_no_word(self):
        self.erika.send(self.cid, "morgen", later=int(time.time()) + 86400)
        mid = next(m["mid"] for m in self.erika.chats[self.cid]["messages"] if m.get("text") == "morgen")
        self.erika.chats[self.cid]["messages"][-1]["at"] = int(time.time())
        self.erika.edit(self.cid, mid, "übermorgen")
        self.erika.unsend(self.cid, mid)
        self.assertNotIn("nachtraege", self.erika.profiles)

    def test_not_for_a_new_device_or_a_backup(self):
        self.off(self.erika)
        self.change()
        with self.erika.lock:
            self.assertNotIn("nachtraege", self.erika._history()["profile"])
        self.assertIn("nachtraege", self.erika.profiles)

    def test_my_other_devices_hear_it_when_it_is_out(self):
        self.erika.fetch()
        back = self.off(self.erika)
        self.change()
        back()
        sent, real = [], self.erika.server.call
        with mock.patch.object(self.erika.server, "call", lambda m, p, *a, **k: (sent.append(a[0]["to"]) if p == "/v1/messages" else None, real(m, p, *a, **k))[1]):
            self.erika.resend_failed()
        self.assertEqual([sorted(to) for to in sent], [sorted(self.erika.targets(self.cid))] * 3)


if __name__ == "__main__":
    import unittest
    unittest.main()
