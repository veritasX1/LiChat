"""What is said about a message arrives before the message itself (frueh.py, a3f34ebe): somebody's mailbox was full, and what waited comes in later.

    cd linux && python3 -m unittest discover -s tests
"""

import json
import time
from pathlib import Path
from unittest import mock

import test_account
from test_account import Base
from lichat.frueh import in_rounds


class Early(Base):
    link = test_account.Devices.link

    def setUp(self):
        super().setUp()
        self.erika, self.max, self.otto = self.all = [self.person(n) for n in ("erika", "max", "otto")]
        self.cid = self.erika.start(["max", "otto"], "Verein")
        self.settle()

    def settle(self, *more):
        for _ in range(3):
            for account in (*self.all, *more):
                account.resend_failed()
                account.fetch()

    def written(self, text="Hallo", by=None):
        by = by or self.max
        by.send(self.cid, text)
        return by.chats[self.cid]["messages"][-1]["mid"]

    def late(self, job, account=None):
        """Everything [job] gives to [account] comes in before what was in the mailbox already → the news."""
        account = account or self.otto
        there = [m["id"] for m in account.server.call("GET", "/v1/messages")["messages"]]
        self.assertTrue(there)
        job()
        real, held = account.server.call, [True]

        def call(method, path, *args, **more):
            answer = real(method, path, *args, **more)
            if method == "GET" and path.startswith("/v1/messages") and held[0]:
                answer["messages"] = [m for m in answer["messages"] if m["id"] not in there]
            return answer
        with mock.patch.object(account.server, "call", call):
            first = account.fetch()
            self.between(account)
            held[0] = False
            return first + account.fetch()

    def between(self, account):
        """Nothing, unless a test says so."""

    def at(self, account, mid):
        return account.find_message(self.cid, mid)

    def test_a_reaction(self):
        mid = self.written()
        self.erika.fetch()
        news = self.late(lambda: self.erika.react(self.cid, mid, "❤️"))
        self.assertEqual(self.at(self.otto, mid)["reaktionen"], {"erika": "❤️"})
        self.assertEqual([("text" in n, n.get("reaction")) for n in news if "receipt" not in n], [(True, None), (False, "❤️")], "erst die Nachricht, dann das Herz")
        self.assertNotIn("frueh", self.otto.chats[self.cid])

    def test_a_reaction_taken_back(self):
        mid = self.written()
        self.erika.fetch()
        self.late(lambda: (self.erika.react(self.cid, mid, "❤️"), self.erika.react(self.cid, mid, "")))
        self.assertFalse(self.at(self.otto, mid).get("reaktionen"))

    def test_after_a_new_start(self):
        mid = self.written()
        self.erika.fetch()
        self.between = lambda account: account._load()
        self.late(lambda: self.erika.react(self.cid, mid, "👍"))
        self.assertEqual(self.at(self.otto, mid)["reaktionen"], {"erika": "👍"})

    def test_called_back_on_another_device(self):
        """Nobody may read what is called back, nor hear of it in a notification."""
        laptop = self.link(self.max)
        self.settle(laptop)
        mid = self.written("Das war für jemand anderen")
        laptop.fetch()
        news = self.late(lambda: laptop.unsend(self.cid, mid))
        self.assertTrue(self.at(self.otto, mid)["zurueckgerufen"])
        self.assertNotIn("jemand anderen", str(news) + str(self.otto.chats[self.cid]))

    def test_corrected_on_another_device(self):
        laptop = self.link(self.max)
        self.settle(laptop)
        mid = self.written("um drei")
        laptop.fetch()
        news = self.late(lambda: laptop.edit(self.cid, mid, "um vier"))
        self.assertEqual((self.at(self.otto, mid)["text"], [n["text"] for n in news if "text" in n]), ("um vier", ["um vier"]))

    def test_nonsense(self):
        mid = self.written()
        self.erika.fetch()
        self.late(lambda: [self.erika._group_message(self.cid, {"mid": mid, **what}) for what in (
            {"t": "zurueckrufen", "at": -5}, {"t": "reaktion", "emoji": "kein Herz"}, {"t": "reaktion", "emoji": ["👍"]}, {"t": "reaktion", "emoji": "👍"})])
        self.assertEqual((self.at(self.otto, mid)["text"], self.at(self.otto, mid)["reaktionen"], self.said_unreadable()), ("Hallo", {"erika": "👍"}, 1), "nur die unmögliche Zeit fällt auf, wie immer schon beim Eintreffen")

    def said_unreadable(self):
        return sum("entschlüsselt" in m.get("text", "") for m in self.otto.chats[self.cid]["messages"])

    def test_only_who_wrote_it(self):
        mid = self.written()
        self.erika.fetch()
        self.late(lambda: [self.erika._group_message(self.cid, {"t": t, "mid": mid, "at": int(time.time()), "text": "gefälscht"}) for t in ("bearbeiten", "zurueckrufen")])
        self.assertEqual((self.at(self.otto, mid)["text"], self.at(self.otto, mid).get("zurueckgerufen")), ("Hallo", None))

    def test_pinned(self):
        mid = self.written()
        self.erika.fetch()
        self.late(lambda: self.erika.pin_message(self.cid, mid))
        self.assertEqual(self.otto.pinned_message(self.cid)["mid"], mid)

    def test_pinned_and_something_else_since(self):
        """The later one counts, also when what was pinned first turns up now."""
        old = self.written("alt")
        self.settle()
        mid = self.written()
        self.erika.fetch()
        self.late(lambda: (self.erika.pin_message(self.cid, mid), self.erika.pin_message(self.cid, old)))
        self.assertEqual(self.otto.pinned_message(self.cid)["mid"], old)

    def test_pinned_and_i_pinned_since(self):
        old = self.written("alt")
        self.settle()
        mid = self.written()
        self.erika.fetch()
        self.between = lambda account: account.pin_message(self.cid, old)
        self.late(lambda: self.erika.pin_message(self.cid, mid))
        self.settle()
        self.assertEqual([a.pinned_message(self.cid)["mid"] for a in self.all], [old] * 3)

    def test_opened_once_on_my_other_device(self):
        laptop = self.link(self.otto)
        self.settle(laptop)
        self.max.send_attachment(self.cid, test_account.test_image(self.root / "e.jpg").read_bytes(), "e.jpg", "image/jpeg", "bild", once=True)
        mid = self.max.chats[self.cid]["messages"][-1]["mid"]
        laptop.fetch()
        self.late(lambda: laptop.open_once(self.cid, mid))
        self.assertEqual(self.otto.once_state(self.at(self.otto, mid)), "geoeffnet")

    def test_it_never_comes(self):
        """Kept for a while, not more than there is room for, and gone with the conversation."""
        say = lambda n: self.erika._group_message(self.cid, {"t": "reaktion", "mid": f"{n:016x}", "emoji": "👍"})
        say(1), self.otto.fetch()
        chat = self.otto.chats[self.cid]
        self.assertEqual(len(chat["frueh"]), 1)
        self.otto.vanish_due(now=time.time() + 6 * 86400)
        self.assertIn("frueh", chat)
        self.otto.vanish_due(now=time.time() + 8 * 86400)
        self.assertNotIn("frueh", chat)
        with mock.patch("lichat.frueh.MOST", 3):
            for n in range(5):
                say(n)
            self.otto.fetch()
        self.assertEqual(len(chat["frueh"]), 3)
        with mock.patch("lichat.frueh.EACH", 2):
            self.max._group_message(self.cid, {"t": "reaktion", "mid": "a" * 16, "emoji": "👍"})
            for n in range(5):
                say(n)
            self.otto.fetch()
        self.assertEqual([e["von"] for e in chat["frueh"]].count("max"), 1, "Erika nimmt Max den Platz nicht weg")
        self.erika.set_vanish(self.cid, 3600)
        self.settle()
        self.otto.vanish_due(now=time.time() + 3700)
        self.assertNotIn("frueh", chat, "nicht länger als die Nachrichten selbst")
        say(1), self.otto.fetch()
        self.otto.delete_chat(self.cid)
        self.otto.purge(self.cid)
        self.assertNotIn("frueh", chat)
        self.assertNotIn("frueh", str(self.otto._history()["chats"]))


class Rounds(Base):
    """In one mailbox, somebody's words lie behind many changes of the group (0d1703cd)."""

    def setUp(self):
        super().setUp()
        self.erika, self.max, self.otto = (self.person(n) for n in ("erika", "max", "otto"))
        self.cid = self.erika.start(["max", "otto"], "Verein")
        for account in (self.max, self.otto, self.erika, self.max, self.otto):
            account.fetch()

    def behind(self, first, *rest):
        """Otto reads what [first] gave him after all that [rest] did."""
        first()
        there = [m["id"] for m in self.otto.server.call("GET", "/v1/messages")["messages"]]
        for job in rest:
            job()
        real = self.otto.server.call

        def call(method, path, *args, **more):
            answer = real(method, path, *args, **more)
            if method == "GET" and path.startswith("/v1/messages"):
                answer["messages"].sort(key=lambda m: m["id"] in there)
            return answer
        with mock.patch.object(self.otto.server, "call", call):
            self.otto.fetch()

    def texts(self):
        return [m["text"] for m in self.otto.chats[self.cid]["messages"] if m.get("text") and not m.get("system")]

    def unreadable(self):
        return sum("entschlüsselt" in m.get("text", "") for m in self.otto.chats[self.cid]["messages"])

    def changes(self, n):
        for i in range(n):
            self.erika.add(self.cid, [self.person(f"gast{i}").username])

    def test_words_from_long_before(self):
        self.behind(lambda: self.max.send(self.cid, "früher"), lambda: self.changes(6), lambda: self.erika.send(self.cid, "später"))
        self.assertEqual((self.texts(), self.unreadable()), (["früher", "später"], 0))
        self.assertEqual(sorted(self.otto.members(self.cid)), sorted(self.erika.members(self.cid)))

    def test_a_change_from_long_before(self):
        """The change itself is late: all that follows waits for it, and is read."""
        self.behind(lambda: self.changes(1), lambda: self.erika.send(self.cid, "danach"), lambda: self.erika.remove(self.cid, ["gast0"]), lambda: self.erika.send(self.cid, "Schluss"))
        self.assertEqual((self.texts(), self.unreadable()), (["danach", "Schluss"], 0))
        self.assertEqual(sorted(self.otto.members(self.cid)), ["erika", "max", "otto"])

    def test_the_same_as_on_android(self):
        cases = json.loads((Path(__file__).resolve().parents[2] / "shared" / "postfach" / "runden.json").read_text())["faelle"]
        self.assertGreater(len(cases), 10)
        for case in cases:
            with self.subTest(case["name"]):
                self.assertEqual(in_rounds([p if isinstance(p, str) else (p[0].encode(), p[1], p[2]) for p in case["pakete"]]), case["erwartet"])

    def test_only_what_has_to(self):
        """Two conversations, an invitation, nonsense: whatever is not in the way stays where it is."""
        other = self.max.start(["otto"], "Zwei")
        self.max.send(other, "drüben")
        self.erika.send(self.cid, "eins"), self.erika.send(self.cid, "zwei")
        items = self.otto.server.call("GET", "/v1/messages")["messages"]
        self.assertEqual(self.otto._in_rounds(items), items)
        odd = [{"id": 1, "blob": "!!"}, {"id": 2, "blob": ""}, {"id": 3, "blob": 7}, {"id": 4, "blob": "AAAA", "art": "fediverse"}]
        self.assertEqual(self.otto._in_rounds(odd + items), odd + items)
        self.otto.fetch()
        self.assertEqual(self.texts(), ["eins", "zwei"])


if __name__ == "__main__":
    import unittest
    unittest.main()
