"""After a break this device takes over what it has missed before it writes (aufholen.py).

    cd linux && python3 -m unittest discover -s tests
"""

import threading
import time
import unittest
from unittest import mock

from test_account import Base
from lichat import account as account_module, aufholen
from lichat.account import Account, LiChatError
from lichat_server.store import Store


class AfterABreak(Base):
    def setUp(self):
        super().setUp()
        self.full, real = set(), Store._deliver

        def deliver(store, to, blob, kind=None):
            known, unknown, full = real(store, [d for d in to if d not in self.full], blob, kind)
            return known, unknown, full + [d for d in to if d in self.full]
        patch = mock.patch.object(Store, "_deliver", deliver)
        patch.start()
        self.addCleanup(patch.stop)
        self.erika, self.max, self.otto = map(self.person, ("erika", "max", "otto"))
        self.cid = self.erika.start(["max", "otto"], "Verein")
        for account in (self.max, self.otto, self.erika):
            account.fetch()

    def away(self, changes, before=None):
        """Max is away with a full mailbox; the group changes its keys that often. He comes back, erika's device is off."""
        if before:
            before()
        self.full.add(self.max.device_id)
        for i in range(changes):
            self.person(f"gast{i}")
            self.erika.add(self.cid, [f"gast{i}"])
            self.otto.fetch()
            self.erika.fetch()
        self.full.clear()
        self.max = Account(self.max.folder)

    def epochs(self, *accounts):
        return [a.device.turn(bytes.fromhex(self.cid))[1] for a in accounts]

    def texts(self, account):
        return [m["text"] for m in account.chats[self.cid]["messages"] if m.get("mid")]

    def unreadable(self, account):
        return sum("entschlüsselt" in str(m) for m in account.chats[self.cid]["messages"])

    def later(self, times=3):
        for _ in range(times):
            for account in (self.erika, self.max, self.otto):
                account._full.clear()
                account.fetch()

    def asked(self):
        """What is asked of the list of changes from here on."""
        seen, real = [], account_module.Server.call

        def call(server, method, path, *args, **more):
            if path.endswith("/nachholen"):
                seen.append(path)
            return real(server, method, path, *args, **more)
        patch = mock.patch.object(account_module.Server, "call", call)
        patch.start()
        self.addCleanup(patch.stop)
        return seen

    def test_written_after_many_changes(self):
        for changes in (4, 7):
            with self.subTest(changes):
                self.setUp() if changes == 7 else None
                self.away(changes)
                self.max.send(self.cid, "bin wieder da")
                self.assertEqual(len(set(self.epochs(self.max, self.erika))), 1)
                self.otto.fetch()
                self.assertIn("bin wieder da", self.texts(self.otto))
                self.later()
                for account in (self.erika, self.otto):
                    self.assertEqual((self.texts(account).count("bin wieder da"), self.unreadable(account)), (1, 0), account.username)
                self.assertEqual(self.unreadable(self.max), 0)          # the changes come by mail once more

    def test_the_group_changes_after_it_was_written_once_more(self):
        """What was written once more lies in the mailbox, and only then the group goes on changing: read in its own round."""
        for later, writes in ((3, False), (4, False), (7, False), (5, True)):
            with self.subTest(later=later, writes=writes):
                if (later, writes) != (3, False):
                    self.setUp()
                said = []

                self.person("gast")

                def step(n):
                    (self.erika.remove if n % 2 else self.erika.add)(self.cid, ["gast"])
                    self.otto.fetch()
                    self.erika.send(self.cid, f"e{n}")
                    self.otto.fetch()
                    self.otto.send(self.cid, f"o{n}")
                    self.erika.fetch()
                    said.extend((f"e{n}", f"o{n}"))
                self.full.add(self.max.device_id)
                for n in range(5):
                    step(n)
                self.full.clear()
                for account in (self.otto, self.erika) * 3:
                    account._full.clear()
                    account.fetch()
                for n in range(5, 5 + later):
                    step(n)
                self.max = Account(self.max.folder)
                if writes:
                    self.max.send(self.cid, "wieder da")
                self.max.fetch()
                self.later()
                self.assertEqual(sorted(t for t in self.texts(self.max) if t in said), sorted(said))
                self.assertEqual((self.unreadable(self.max), self.unreadable(self.otto)), (0, 0))

    def test_a_running_app_after_an_interruption(self):
        self.away(5)
        self.max.fetch()
        self.max._pause.away()
        self.max.send(self.cid, "noch da")
        self.otto.fetch()
        self.assertIn("noch da", self.texts(self.otto))

    def test_the_lid_was_closed(self):
        """Asleep for two days: monotonic knows nothing of it, the program just goes on."""
        running = self.max
        self.away(5)
        real, slept = time.clock_gettime, 2 * 86400
        self.assertFalse(running._pause.stale())
        with mock.patch.object(time, "clock_gettime", lambda clock: real(clock) + (slept if clock == time.CLOCK_BOOTTIME else 0)):
            self.assertTrue(running._pause.stale())
            running.send(self.cid, "wieder aufgeklappt")
        self.otto.fetch()
        self.assertIn("wieder aufgeklappt", self.texts(self.otto))

    def test_whoever_came_in_gets_it_too(self):
        self.away(4)
        self.max.send(self.cid, "an alle")
        guest = Account(self.root / "geraete" / "gast3")
        guest.fetch()
        self.assertIn("an alle", self.texts(guest))
        self.assertEqual(sum("hinzugefügt" in m["text"] for m in self.max.chats[self.cid]["messages"]), 4)       # and max sees who

    def test_only_fetched_nothing_goes_out_that_nobody_can_read(self):
        self.away(5, before=lambda: (self.otto.send(self.cid, "hallo"), self.erika.fetch()))
        self.max.fetch()
        self.max.fetch()
        self.otto.fetch()
        self.erika.fetch()
        self.assertEqual((self.unreadable(self.otto), self.unreadable(self.erika)), (0, 0))
        self.assertIn(self.cid, self.max.profiles["zugestellt_offen"])
        self.max = Account(self.max.folder)              # over a restart, too
        self.assertIn(self.cid, self.max.profiles["zugestellt_offen"])
        self.later()
        self.assertNotIn(self.cid, self.max.profiles["zugestellt_offen"])
        hello = next(m for m in self.otto.chats[self.cid]["messages"] if m["text"] == "hallo")
        self.assertIn("max", hello["zugestellt"])
        self.assertEqual((self.unreadable(self.otto), self.unreadable(self.erika)), (0, 0))

    def test_the_changes_never_come(self):
        """Seven days, then it takes them over by itself."""
        self.away(4, before=lambda: (self.otto.send(self.cid, "hallo"), self.erika.fetch()))
        self.max.fetch()
        self.assertIn(self.cid, self.max.profiles["zugestellt_offen"])
        with self.max.lock:
            self.max.chats[self.cid]["wechsel_fehlen"]["seit"] -= aufholen.WEEK_S + 60
            self.max.save()
        self.max.fetch()
        self.assertNotIn(self.cid, self.max.profiles["zugestellt_offen"])
        self.assertNotIn("wechsel_fehlen", self.max.chats[self.cid])
        self.assertEqual(*self.epochs(self.max, self.erika))
        self.otto.fetch()
        self.assertEqual(self.unreadable(self.otto), 0)

    def test_asked_once(self):
        seen = self.asked()
        self.max = Account(self.max.folder)
        for text in ("eins", "zwei", "drei"):
            self.max.send(self.cid, text)
        self.assertEqual(len(seen), 1)

    def test_typing_asks_nobody(self):
        seen = self.asked()
        self.max = Account(self.max.folder)
        self.max.profiles["tippanzeige"] = True
        self.max.fetch()
        self.assertFalse(self.max.typing(self.cid))
        self.assertEqual(seen, [])
        self.max.send(self.cid, "da")
        self.max._typed.clear()
        self.assertTrue(self.max.typing(self.cid))
        self.assertEqual(len(seen), 1)

    def test_taken_out_meanwhile(self):
        """What he writes then goes to nobody, and he is told why."""
        self.full.add(self.max.device_id)
        self.erika.remove(self.cid, ["max"])
        self.full.clear()
        self.max = Account(self.max.folder)
        with self.assertRaisesRegex(LiChatError, "nicht mehr in diesem Gespräch"):
            self.max.send(self.cid, "hört mich wer")
        self.otto.fetch()
        self.assertNotIn("hört mich wer", self.texts(self.otto))

    def test_what_waits_here(self):
        """A message of max that waits for room at otto, five changes during a break of max."""
        self.full.add(self.otto.device_id)
        self.max.send(self.cid, "wartet auf Otto")
        self.assertTrue(self.max.profiles["ohne_schluessel"])
        self.erika.fetch()
        self.full = self.full        # otto stays full while the group changes
        for i in range(5):
            self.person(f"neu{i}")
            self.erika.add(self.cid, [f"neu{i}"])
        self.full.clear()
        self.max = Account(self.max.folder)
        self.later(5)
        self.assertEqual(self.texts(self.otto).count("wartet auf Otto"), 1)
        self.assertEqual(self.unreadable(self.otto), 0)
        self.assertFalse(self.max.profiles["ohne_schluessel"])

    def test_waiting_receipts_hold_up_no_other_chat(self):
        """Only receipts wait here for the changes of one group; what is written to the same person elsewhere goes out at once."""
        other = self.max.start(["otto"])
        self.otto.fetch()
        self.otto.send(self.cid, "hallo")
        self.full.add(self.otto.device_id)
        self.max.fetch()                  # „zugestellt“ has no room at otto
        self.assertEqual({e.get("was") for e in self.max.profiles["ohne_schluessel"] if e.get("chat") == self.cid}, {"quittung"})
        self.full = {self.max.device_id}
        with mock.patch.object(Store, "_deliver", Store._deliver):
            for i in range(4):
                self.person(f"neu{i}")
                self.erika.add(self.cid, [f"neu{i}"])
        self.full.clear()
        self.max = Account(self.max.folder)
        self.max.send(other, "nur für dich")
        self.otto.fetch()
        self.assertIn("nur für dich", [m["text"] for m in self.otto.chats[other]["messages"]])
        self.assertEqual(self.unreadable(self.otto), 0)

    def test_name_and_picture_wait(self):
        self.away(4)
        self.max.fetch()
        self.max.set_name("Max", "Mustermann")
        self.assertIn(self.cid, self.max.profiles["bild_offen"])
        self.assertIn(self.cid, Account(self.max.folder).profiles["bild_offen"])
        self.later()
        self.assertNotIn(self.cid, self.max.profiles["bild_offen"])
        self.assertEqual(self.otto.profiles["names"]["max"], {"vorname": "Max", "nachname": "Mustermann"})
        self.assertEqual(self.unreadable(self.otto), 0)

    def test_news_from_the_look_before_are_told(self):
        """No standing connection (lichat-cli): the next fetch says it, nothing is swallowed."""
        self.otto.send(self.cid, "Frage")
        self.max = Account(self.max.folder)
        self.max.send(self.cid, "Antwort")
        self.assertIn("Frage", [n.get("text") for n in self.max.fetch()])
        self.otto.send(self.cid, "Noch eine")
        self.max = Account(self.max.folder)
        self.max.send(self.cid, "Noch etwas")
        self.assertIn("Noch eine", [n.get("text") for n in self.max.news_on_the_way()])
        self.assertEqual([n for n in self.max.fetch() if n.get("text")], [])

    def test_my_server_is_out_of_reach(self):
        self.max = Account(self.max.folder)
        self.max.server.url = "http://127.0.0.1:9"
        with self.assertRaises(LiChatError):
            self.max.send(self.cid, "später")
        self.assertEqual(self.max.chats[self.cid]["messages"][-1]["status"], "fehler")

    def test_another_server_hangs(self):
        """Three seconds, then it goes out as before; asked again only after a minute."""
        self.max = Account(self.max.folder)
        self.max.fetch()
        asked, go = [], threading.Event()
        self.addCleanup(go.set)

        def order(cid, listing, question, again=False):
            asked.append(cid)
            go.wait(20)
            raise LiChatError("nicht erreichbar")
        with mock.patch.object(self.max, "_is_far", return_value=True), mock.patch.object(self.max, "_order", order), \
                mock.patch.object(aufholen, "ELSEWHERE_S", 0.3):
            begun = time.monotonic()
            self.max._pause.ready(self.cid)
            self.assertLess(time.monotonic() - begun, 2)
            self.max._pause.ready(self.cid)
            self.assertTrue(self.max._pause.known(self.cid))
        self.assertEqual(len(asked), 1)

    def test_a_device_goes_after_a_break(self):
        """Signing a device off is a change of the group: it never waits."""
        self.away(4)
        self.max.fetch()
        self.max._change(self.cid, lambda: {"commit": self.max.device.update_keys(bytes.fromhex(self.cid)),
                                            "roster": self.max.chats[self.cid]["roster"], "rest": self.max.targets(self.cid)})
        self.otto.fetch()
        self.assertEqual(*self.epochs(self.max, self.otto))


if __name__ == "__main__":
    unittest.main()
