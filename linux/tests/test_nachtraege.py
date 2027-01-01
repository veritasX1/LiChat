"""Called back, corrected, a reaction: the others hear of it, however the connection was at that moment (nachtraege.py, 4332da11).

    cd linux && python3 -m unittest discover -s tests
"""

import time
from unittest import mock

import test_ablage
import test_account
from test_account import Base
from lichat import umfrage
from lichat.account import NO_WAY, Account, LiChatError


class Addenda(test_ablage.Beside, Base):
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

    def poll(self):
        self.erika.send_poll(self.cid, {"frage": "Wann?", "antworten": ["Samstag", "Sonntag"], "mehrfach": False})
        self.bernd.fetch()
        return self.erika.chats[self.cid]["messages"][-1]["mid"]

    def votes(self, account, mid):
        return umfrage.counted(account.find_message(self.cid, mid))

    def try_(self, what, *args):
        with self.assertRaises(LiChatError) as caught:
            what(*args)
        self.assertEqual(str(caught.exception), "Das ist noch nicht bei den anderen. LiChat versucht es weiter.")

    def vote(self, account, mid, number):
        self.try_(account.send_vote, self.cid, mid, account.choose(self.cid, mid, number))

    def test_a_vote_whose_answer_got_lost(self):
        """41729119: it counted for everybody but me."""
        for lost in (True, False):
            with self.subTest(lost):
                mid = self.poll()
                back = self.off(self.bernd, lost=lost)
                self.vote(self.bernd, mid, 0)
                self.vote(self.bernd, mid, 1)
                self.assertEqual((self.votes(self.bernd, mid), self.bernd.still_here(self.cid, mid)), ({"bernd": [1]}, {"stimme"}))
                self.assertEqual(len(self.bernd.profiles["nachtraege"]), 1, "nur die letzte zählt")
                back()
                again = Account(self.bernd.folder)                   # also after a new start
                self.assertEqual(again.resend_failed(), 1)
                self.bernd = again
                self.erika.fetch()
                self.assertEqual((self.votes(self.erika, mid), self.votes(again, mid), again.still_here(self.cid, mid)), ({"bernd": [1]}, {"bernd": [1]}, set()))

    def test_the_end_of_a_poll_whose_answer_got_lost(self):
        for lost in (True, False):
            with self.subTest(lost):
                mid = self.poll()
                self.bernd.send_vote(self.cid, mid, self.bernd.choose(self.cid, mid, 0))
                self.erika.fetch()
                back = self.off(self.erika, lost=lost)
                self.vote(self.erika, mid, 1)
                self.try_(self.erika.end_poll, self.cid, mid)
                self.assertRaises(LiChatError, self.erika.choose, self.cid, mid, 0)
                back()
                self.assertEqual(self.erika.resend_failed(), 2)
                self.bernd.fetch(), self.erika.fetch()
                ends = [a.find_message(self.cid, mid)["umfrage_ende"] for a in (self.erika, self.bernd)]
                self.assertEqual(ends[0], ends[1])
                self.assertEqual(self.votes(self.bernd, mid), {"erika": [1], "bernd": [0]})
                self.assertEqual(self.votes(self.erika, mid), {"erika": [1], "bernd": [0]})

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

    def test_a_poll_tried_again_while_connected(self):
        """What waits of a poll holds lists: it went out only with the next connection, and so did everything else that waited."""
        mid = self.poll()
        back = self.off(self.erika)
        self.vote(self.erika, mid, 1)
        self.try_(self.erika.end_poll, self.cid, mid)
        self.assertRaises(LiChatError, self.erika.edit, self.cid, self.mids["zwei"], "NEU")
        start = int(time.time())
        self.assertEqual(self.erika.resend_now(start), 0)
        back()
        self.assertEqual((self.erika.resend_now(start + 5), self.erika.resend_now(start + 15)), (0, 3))
        self.bernd.fetch()
        self.assertEqual((self.votes(self.bernd, mid), self.at(self.bernd, "zwei")["text"]), ({"erika": [1]}, "NEU"))
        self.assertIn("umfrage_ende", self.bernd.find_message(self.cid, mid))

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


class OnceInAGroup(Base):
    """The group's name, its picture, what is pinned, and the word about a screenshot (731254d6)."""
    off = Addenda.off
    LATER = "noch nicht bei den anderen"

    def setUp(self):
        super().setUp()
        self.erika, self.max, self.otto = self.all = [self.person(n) for n in ("erika", "max", "otto")]
        self.cid = self.erika.start(["max", "otto"], "Verein")
        self.settle()
        self.erika.send(self.cid, "Hallo")
        self.mid = self.erika.chats[self.cid]["messages"][-1]["mid"]
        self.settle()

    def settle(self):
        for _ in range(3):
            for account in self.all:
                account.resend_failed()
                account.fetch()

    def offline(self, how, *what, account=None, lost=False):
        account = account or self.erika
        self.off(account, lost)
        with self.assertRaisesRegex(LiChatError, self.LATER):
            getattr(account, how)(self.cid, *what)

    def have(self, field):
        return [a.chats[self.cid].get(field) or "" for a in self.all]

    def said(self, account, words):
        return sum(words in m.get("text", "") for m in account.chats[self.cid]["messages"] if m.get("system"))

    def ago(self, seconds, account=None):
        for entry in (account or self.erika).profiles["nachtraege"]:
            entry["nachricht"]["at"] -= seconds

    def test_all_of_them_when_there_is_a_way_again(self):
        picture = test_account.test_image(self.root / "g.jpg")
        self.offline("rename", "Chor")
        self.offline("set_group_picture", picture)
        self.offline("pin_message", self.mid)
        self.offline("report_screenshot", self.mid)
        mock.patch.stopall()
        again = Account(self.erika.folder)          # it survives a new start
        self.erika = self.all[0] = again
        self.assertEqual(again.resend_failed(), 4)
        self.settle()
        self.assertEqual(self.have("title"), ["Chor"] * 3)
        self.assertEqual((len(set(self.have("bild"))), bool(self.have("bild")[0])), (1, True))
        self.assertEqual(self.have("nachricht_angeheftet"), [self.mid] * 3)
        for words in ("„Chor“ genannt", "das Gruppenbild geändert", "Nachricht angeheftet", "ein Bildschirmfoto"):
            self.assertEqual([self.said(a, words) for a in self.all], [1, 1, 1], words)
        self.assertNotIn("nachtraege", again.profiles)

    def test_only_the_last_one_goes_out(self):
        self.offline("rename", "Chor")
        self.offline("rename", "Kegeln")
        self.assertEqual([e["vorher"] for e in self.erika.profiles["nachtraege"]], ["Verein"])
        mock.patch.stopall()
        self.settle()
        self.assertEqual((self.have("title"), self.said(self.max, "„Chor“")), (["Kegeln"] * 3, 0))

    def test_the_answer_was_lost(self):
        self.offline("rename", "Chor", lost=True)
        mock.patch.stopall()
        self.settle()
        self.assertEqual((self.have("title"), self.said(self.max, "„Chor“ genannt")), (["Chor"] * 3, 1))
        self.offline("pin_message", self.mid, lost=True)
        mock.patch.stopall()
        self.settle()
        self.assertEqual((self.have("nachricht_angeheftet"), self.said(self.max, "angeheftet")), ([self.mid] * 3, 1))

    def test_somebody_else_later_than_me(self):
        for how, field, mine, theirs in (("rename", "title", "Chor", "Kegeln"), ("pin_message", "nachricht_angeheftet", self.mid, None)):
            if theirs is None:
                self.max.pin_message(self.cid, self.mid)
                self.settle()
                self.offline("pin_message", None)
                mine, theirs = None, self.mid
                self.max.send(self.cid, "neu")
                theirs = self.max.chats[self.cid]["messages"][-1]["mid"]
            else:
                self.offline(how, mine)
            self.ago(60)
            getattr(self.max, how)(self.cid, theirs)
            mock.patch.stopall()
            self.erika.resend_failed()          # sends before it fetches: what it missed comes first all the same
            self.settle()
            self.assertEqual(self.have(field), [theirs] * 3)
            self.assertNotIn("nachtraege", self.erika.profiles)

    def test_somebody_else_before_me(self):
        self.max.rename(self.cid, "Kegeln")
        self.offline("rename", "Chor")
        self.ago(-60)          # the server took theirs before
        mock.patch.stopall()
        self.erika.fetch()
        self.settle()
        self.assertEqual(self.have("title"), ["Chor"] * 3)

    def test_two_of_us_without_a_way(self):
        self.offline("rename", "Chor")
        self.offline("rename", "Kegeln", account=self.max)
        mock.patch.stopall()
        self.settle()
        self.assertEqual(len(set(self.have("title"))), 1, self.have("title"))

    def test_not_mine_to_change_any_more(self):
        self.offline("rename", "Chor", account=self.max)
        self.offline("set_group_picture", test_account.test_image(self.root / "g.jpg"), account=self.max)
        mock.patch.stopall()
        self.erika.set_roles(self.cid, everybody_names=False)
        self.settle()
        self.assertEqual((self.have("title"), self.have("bild")), (["Verein"] * 3, [""] * 3))
        self.assertEqual((self.said(self.max, "Gruppennamen nicht mehr"), self.said(self.max, "Gruppenbild nicht mehr"), self.said(self.otto, "nicht mehr")), (1, 1, 0))
        self.assertNotIn("nachtraege", self.max.profiles)

    def test_somebody_comes_in_meanwhile(self):
        """Their hello carries the old name: mine is kept, and goes out."""
        self.person("clara")
        self.offline("rename", "Chor")
        mock.patch.stopall()
        self.max.add(self.cid, ["clara"])
        self.erika.fetch()
        self.settle()
        self.assertEqual(self.have("title"), ["Chor"] * 3)

    def test_pinned_and_then_called_back(self):
        """What was pinned before is not pinned any more, for anybody – whether the others ever got the new one or not."""
        for there in (True, False):
            self.erika.pin_message(self.cid, self.mid)
            self.settle()
            self.assertEqual([a.pinned_message(self.cid)["mid"] for a in self.all], [self.mid] * 3)
            if there:
                self.erika.send(self.cid, "neu")
                self.settle()
                self.off(self.erika)
            else:
                self.off(self.erika)
                try:
                    self.erika.send(self.cid, "nie angekommen")
                except LiChatError:
                    pass
            new = self.erika.chats[self.cid]["messages"][-1]["mid"]
            for how in ("pin_message", "unsend"):
                try:
                    getattr(self.erika, how)(self.cid, new)
                except LiChatError:
                    pass
            self.assertIsNone(self.erika.pinned_message(self.cid))
            mock.patch.stopall()
            self.settle()
            self.assertEqual([a.pinned_message(self.cid) for a in self.all], [None] * 3, there)
            self.assertNotIn("nachtraege", self.erika.profiles)

    def test_a_pinned_message_that_is_gone(self):
        self.offline("pin_message", self.mid)
        self.offline("unsend", self.mid)
        mock.patch.stopall()
        self.settle()
        self.assertEqual([a.pinned_message(self.cid) for a in self.all], [None] * 3)
        self.assertEqual((self.said(self.max, "angeheftet"), "nachtraege" in self.erika.profiles), (0, False))

    def test_my_clock_is_ahead(self):
        """Later is later at the server, whatever the clock here says."""
        real = time.time
        with mock.patch("time.time", lambda: real() + 600):
            self.offline("rename", "Chor")
        self.ago(5)
        self.max.rename(self.cid, "Kegeln")
        mock.patch.stopall()
        self.erika.resend_failed()
        self.settle()
        self.assertEqual(self.have("title"), ["Kegeln"] * 3)

    def test_back_to_1_1(self):
        """1.1 reads „mid“ of every note, and would neither write nor react without."""
        self.offline("rename", "Chor")
        self.offline("set_group_picture", test_account.test_image(self.root / "g.jpg"))
        self.assertEqual([e["nachricht"]["mid"] for e in self.erika.profiles["nachtraege"]], ["", ""])


class OpenedOnce(Base):
    """A one-time picture: opened without a way to the server, it is so on my other device and for the sender all the same (731254d6)."""
    off, link = Addenda.off, test_account.Devices.link

    def setUp(self):
        super().setUp()
        self.erika, self.phone = self.person("erika"), self.person("bernd")
        self.cid = self.erika.start(["bernd"])
        self.phone.fetch()
        self.laptop = self.link(self.phone)
        self.laptop.fetch(), self.erika.fetch()
        photo = test_account.test_image(self.root / "e.jpg").read_bytes()
        self.erika.send_attachment(self.cid, photo, "e.jpg", "image/jpeg", "bild", once=True)
        self.mid = self.erika.chats[self.cid]["messages"][-1]["mid"]
        self.phone.fetch()

    def state(self, account):
        return account.once_state(account.find_message(self.cid, self.mid))

    def kept(self):
        return (self.root / "server" / "anhaenge" / self.erika.find_message(self.cid, self.mid)["anhang"]["id"]).exists()

    def open_without_a_way(self, lost=False):
        self.off(self.phone, lost)
        self.assertGreater(len(self.phone.open_once(self.cid, self.mid)), 1000, "geladen ist es: dann ist es auch zu sehen")
        self.assertEqual(Account(self.phone.folder).profiles["nachtraege"][0]["nachricht"]["t"], "einmal_geoeffnet")
        mock.patch.stopall()

    def told(self):
        for account in (self.phone, self.laptop, self.erika):
            account.resend_failed()
            account.fetch()
        self.assertEqual((self.state(self.phone), self.state(self.laptop)), ("geoeffnet", "geoeffnet"))
        with self.assertRaises(LiChatError):
            self.laptop.open_once(self.cid, self.mid)
        self.assertIn("bernd", self.erika.find_message(self.cid, self.mid).get("geoeffnet_von", {}))
        self.assertFalse(self.kept(), "alle haben es gesehen: vom Server gelöscht")
        self.assertNotIn("nachtraege", self.phone.profiles)

    def test_the_way_is_gone_once_it_is_loaded(self):
        for lost in (False, True):
            with self.subTest(lost=lost):
                self.open_without_a_way(lost)
                self.told()
                self.erika.send_attachment(self.cid, test_account.test_image(self.root / "f.jpg").read_bytes(), "f.jpg", "image/jpeg", "bild", once=True)
                self.mid = self.erika.chats[self.cid]["messages"][-1]["mid"]
                self.phone.fetch()

    def test_ended_before_anything_was_said(self):
        """A voice message: marked when it begins to play, said afterwards."""
        self.assertTrue(self.phone.mark_opened(self.cid, self.mid))
        self.phone = Account(self.phone.folder)
        self.told()

    def test_deleted_here_meanwhile(self):
        self.open_without_a_way()
        self.phone.delete_message(self.cid, self.mid)
        self.phone.resend_failed()
        self.laptop.fetch()
        self.assertEqual(self.state(self.laptop), "geoeffnet")

    def test_the_server_does_not_know_it_any_more(self):
        self.open_without_a_way()
        self.phone.server.call("POST", self.phone._kept_at(self.phone.find_message(self.cid, self.mid)["anhang"], "/gesehen"), {})
        self.told()


if __name__ == "__main__":
    import unittest
    unittest.main()
