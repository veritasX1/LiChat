"""No room in somebody's mailbox: nothing is lost – what comes later waits behind it, or a change of keys would be missing."""

import time
import unittest

from unittest import mock

import test_account
from lichat import fern

from lichat_server import store as store_module


class Full(test_account.Base):
    def no_room(self, *devices):
        """The mailboxes of these devices take nothing more."""
        real = store_module.Store._deliver

        def deliver(store, to, blob, kind=None):
            known, unknown, full = real(store, [d for d in to if d not in devices], blob, kind)
            return known, unknown, full + [d for d in to if d in devices]
        return mock.patch.object(store_module.Store, "_deliver", deliver)

    def later(self, *people):
        """The next try is due."""
        for person in people:
            person._full.update({d: (0, pause) for d, (_, pause) in person._full.items()})

    def texts(self, person, cid):
        return [m["text"] for m in person.chats[cid]["messages"] if m.get("text") and not m.get("system")]

    def test_nothing_is_lost(self):
        erika, max_ = self.person("erika"), self.person("max")
        cid = erika.start(["max"])
        max_.fetch()
        erika.send(cid, "eins")
        with self.no_room(max_.device_id):
            erika.send(cid, "zwei"), erika.send(cid, "drei")
            first, second = erika.chats[cid]["messages"][-3], erika.chats[cid]["messages"][-1]
            self.assertEqual(erika.tick(cid, first)[0], "gesendet")
            self.assertEqual(erika.tick(cid, second)[0], "unterwegs", "said at once, not only when somebody asks")
        max_.fetch()
        self.later(erika)
        erika.fetch()
        max_.fetch()
        self.assertEqual(self.texts(max_, cid), ["eins", "zwei", "drei"])
        self.assertEqual(erika.profiles["ohne_schluessel"], [])
        erika.fetch()
        self.assertEqual(erika.tick(cid, second)[0], "zugestellt")

    def test_in_order_with_a_change_of_keys(self):
        """The commit was what did not fit: without it nothing after it could be read, not even once there is room again."""
        erika, max_, otto, hans = (self.person(n) for n in ("erika", "max", "otto", "hans"))
        cid = erika.start(["max", "otto"], "Verein")
        max_.fetch(), otto.fetch()
        erika.send(cid, "vorher")
        with self.no_room(max_.device_id):
            erika.add(cid, ["hans"])
        otto.fetch(), hans.fetch()
        erika.send(cid, "nachher")                 # there is room again, but the commit goes first
        otto.fetch(), hans.fetch()
        self.assertEqual(self.texts(hans, cid), ["nachher"])
        max_.fetch()
        self.assertEqual(self.texts(max_, cid), ["vorher"])
        self.later(erika)
        erika.send(cid, "danach")
        max_.fetch(), otto.fetch()
        self.assertEqual(self.texts(max_, cid), ["vorher", "nachher", "danach"])
        self.assertEqual(self.texts(otto, cid), ["vorher", "nachher", "danach"], "whoever had room waited for nobody")

    def test_one_of_two_devices(self):
        """An old tablet nobody switches on: the message has arrived all the same, and the server is not asked with every one."""
        erika, max_ = self.person("erika"), self.person("max")
        tablet = test_account.Devices.link(self, max_, "tablet")
        cid = erika.start(["max"])
        max_.fetch(), tablet.fetch()
        with self.no_room(tablet.device_id):
            for n in range(4):
                erika.send(cid, str(n))
                max_.fetch()
            erika.fetch()
            self.assertEqual({erika.tick(cid, m)[0] for m in erika.chats[cid]["messages"] if m.get("text")}, {"zugestellt"})
            asked = []
            real = erika.server.call
            with mock.patch.object(erika.server, "call", lambda method, path, body=None, **more: (asked.append(body), real(method, path, body, **more))[1]):
                erika.send(cid, "4")
            self.assertEqual([b["to"] for b in asked if b and "blob" in b], [[max_.device_id]])
        self.later(erika)
        tablet.fetch()
        erika.fetch()
        tablet.fetch()
        self.assertEqual(self.texts(tablet, cid), ["0", "1", "2", "3", "4"])

    def test_given_up_after_thirty_days(self):
        erika, max_ = self.person("erika"), self.person("max")
        cid = erika.start(["max"])
        max_.fetch()
        with self.no_room(max_.device_id):
            erika.send(cid, "eins")
            mine = erika.chats[cid]["messages"][-1]
            self.later(erika)
            with mock.patch("lichat.fern.time.time", return_value=time.time() + 31 * 86400):
                erika.fetch()
        self.assertEqual(mine["status"], "fehler", "said, not just forgotten")
        self.assertEqual([e for e in erika.profiles["ohne_schluessel"] if e["seit"] < time.time() + 60], [])

    def test_room_for_what_is_written_now(self):
        """A long queue does not use up what the server takes from me."""
        erika, max_ = self.person("erika"), self.person("max")
        cid = erika.start(["max"])
        max_.fetch()
        with self.no_room(max_.device_id):
            erika.send(cid, "eins"), erika.send(cid, "zwei")
        self.later(erika)
        waiting = len(erika.profiles["ohne_schluessel"])
        erika._kept_sent = (time.time(), 199)
        erika._send_kept()
        self.assertEqual(len(erika.profiles["ohne_schluessel"]), waiting - 1)
        erika._kept_sent = (time.time() - 601, 200)
        erika.fetch()
        max_.fetch()
        self.assertEqual(self.texts(max_, cid), ["eins", "zwei"])


class TooMuch(Full):
    """More than may wait here (ba381c32): nothing goes in silence, and a change of keys always fits."""

    def limit(self, count=1000, size=12 << 20):
        for name, value in (("MOST_KEPT", count), ("MOST_BYTES", size)):
            change = mock.patch.object(fern, name, value)
            change.start()
            self.addCleanup(change.stop)

    def write(self, person, cid, *texts):
        """→ those that were said not to have been sent."""
        out = []
        for text in texts:
            try:
                person.send(cid, text)
            except test_account.LiChatError as error:
                self.assertIn("Das Postfach von max ist voll", str(error))
                out.append(text)
        return out

    def states(self, person, cid):
        return {m["text"]: person.tick(cid, m)[0] for m in person.chats[cid]["messages"] if m.get("mid")}

    def again(self, person):
        return test_account.Account(person.folder)

    def rounds(self, sender, *readers, times=3):
        for _ in range(times):
            self.later(sender)
            sender._again = (frozenset(), 0, 0)
            sender.fetch()
            for reader in readers:
                reader.fetch()
        sender.fetch()

    def pair(self):
        erika, max_ = self.person("erika"), self.person("max")
        cid = erika.start(["max"])
        max_.fetch(), erika.fetch()
        return erika, max_, cid

    def overflow(self, wanted):
        erika, max_, cid = self.pair()
        all_ = list("abcdef")
        with self.no_room(max_.device_id):
            self.assertEqual(self.write(erika, cid, *all_), wanted)
            states = self.states(erika, cid)
            self.assertEqual({t for t, s in states.items() if s == "fehler"}, set(wanted))
            erika.resend_now()
            erika = self.again(erika)                # ended and started again
            self.assertEqual(self.states(erika, cid), states)
            self.later(erika)
            erika.fetch(), erika.resend_failed()
            self.assertEqual(self.states(erika, cid), states)
            with self.assertRaises(test_account.LiChatError):
                erika.retry(cid, erika.chats[cid]["messages"][-1]["mid"])
        self.later(erika)
        erika.retry(cid, erika.chats[cid]["messages"][-1]["mid"])         # the last one tapped: the older ones go first
        self.rounds(erika, max_)
        self.assertEqual(self.texts(max_, cid), all_)
        self.assertEqual(set(self.states(erika, cid).values()), {"zugestellt"})
        self.assertEqual((erika.profiles["ohne_schluessel"], erika.profiles["nicht_gepasst"]), ([], []))
        self.assertFalse(any(m.get("kein_platz") for m in erika.chats[cid]["messages"]))
        self.write(erika, cid, "danach")
        max_.fetch()
        self.assertEqual(self.texts(max_, cid), [*all_, "danach"])

    def test_too_many_packets(self):
        self.limit(count=3)
        self.overflow(["d", "e", "f"])

    def test_too_many_bytes(self):
        erika, max_, cid = self.pair()
        with self.no_room(max_.device_id):
            erika.send(cid, "groß")
        self.limit(size=3 * len(erika.profiles["ohne_schluessel"][0]["blob"]) + 100)
        self.rounds(erika, max_)
        with self.no_room(max_.device_id):
            self.assertEqual(self.write(erika, cid, *"abcde"), ["d", "e"])
        self.rounds(erika, max_)
        self.assertEqual(self.texts(max_, cid), ["groß", *"abcde"])

    def test_at_the_real_limits(self):
        erika, max_, cid = self.pair()
        packet = {"to": [max_.device_id], "blob": "", "seit": int(time.time())}
        with self.no_room(max_.device_id):
            erika.send(cid, "davor")          # from here on it is known: no room
            for queue in ([dict(packet) for _ in range(999)], [{**packet, "blob": "x" * ((12 << 20) - 5000)}]):
                erika.profiles["ohne_schluessel"] = list(queue)
                self.assertEqual(self.write(erika, cid, "passt"), [])
                erika.profiles["ohne_schluessel"] += [packet] if len(queue) > 1 else [{**packet, "blob": "x" * 5000}]
                count = len(erika.profiles["ohne_schluessel"])
                self.assertEqual(self.write(erika, cid, "passt nicht"), ["passt nicht"])
                self.assertEqual(len(erika.profiles["ohne_schluessel"]), count)

    def test_only_one_in_the_group_is_full(self):
        self.limit(count=2)
        erika, max_, otto = (self.person(n) for n in ("erika", "max", "otto"))
        cid = erika.start(["max", "otto"], "Verein")
        max_.fetch(), otto.fetch(), erika.fetch()
        with self.no_room(max_.device_id):
            self.assertEqual(self.write(erika, cid, *"abcd"), ["c", "d"])
            otto.fetch()
            self.assertEqual(self.texts(otto, cid), list("abcd"), "whoever has room waits for nobody")
            erika = self.again(erika)
            self.assertEqual(self.states(erika, cid)["c"], "fehler")
        sent, real = [], erika.server.call
        with mock.patch.object(erika.server, "call", lambda method, path, body=None, **more: (sent.append(body), real(method, path, body, **more))[1]):
            self.rounds(erika, max_, times=1)
        self.assertEqual({d for b in sent if isinstance(b, dict) and "blob" in b for d in b["to"]}, {max_.device_id}, "nobody gets it twice")
        self.rounds(erika, max_, otto)
        for reader in (max_, otto):
            self.assertEqual(self.texts(reader, cid), list("abcd"))
        self.assertEqual(set(self.states(erika, cid).values()), {"zugestellt"})

    def test_only_one_of_two_devices_is_full(self):
        self.limit(count=2)
        erika, max_ = self.person("erika"), self.person("max")
        tablet = test_account.Devices.link(self, max_, "tablet")
        cid = erika.start(["max"])
        max_.fetch(), tablet.fetch(), erika.fetch()
        with self.no_room(tablet.device_id):
            self.assertEqual(self.write(erika, cid, *"abcd"), [], "the person has it")
            max_.fetch(), erika.fetch()
            self.assertEqual(set(self.states(erika, cid).values()), {"zugestellt"})
            erika = self.again(erika)
        self.rounds(erika, max_, tablet)
        for reader in (max_, tablet):
            self.assertEqual(self.texts(reader, cid), list("abcd"))

    def test_changes_of_keys_alone_reach_the_limit(self):
        self.limit(count=2)
        erika, max_, otto = (self.person(n) for n in ("erika", "max", "otto"))
        for n in range(3):
            self.person(f"hans{n}")
        cid = erika.start(["max", "otto"], "Verein")
        max_.fetch(), otto.fetch(), erika.fetch()
        with self.no_room(max_.device_id):
            for n in range(3):
                erika.add(cid, [f"hans{n}"])
            changes = [e for e in erika.profiles["ohne_schluessel"] if erika._about_packet(e["blob"])[1]]
            self.assertEqual(len(changes), 3)
            self.assertEqual(self.write(erika, cid, "a", "b"), ["a", "b"])
            erika.remove(cid, ["hans0"])
            erika = self.again(erika)
            self.assertEqual(self.write(erika, cid, "c"), ["c"])
        self.rounds(erika, max_, otto)
        for reader in (max_, otto):
            self.assertEqual(self.texts(reader, cid), ["a", "b", "c"])
            self.assertEqual(sorted(reader.members(cid)), ["erika", "hans1", "hans2", "max", "otto"])
            self.assertFalse([m for m in reader.chats[cid]["messages"] if "entschlüsselt" in m.get("text", "")])

    def test_an_attachment(self):
        self.limit(count=1)
        erika, max_, cid = self.pair()


        with self.no_room(max_.device_id):
            self.write(erika, cid, "a")
            with self.assertRaises(test_account.LiChatError):
                erika.send_attachment(cid, b"bild" * 50, "Plan.pdf", "application/pdf", "datei")
            erika = self.again(erika)
            self.assertEqual(erika.chats[cid]["messages"][-1]["status"], "fehler")
        self.rounds(erika, max_)
        there = max_.chats[cid]["messages"][-1]
        self.assertEqual(there["anhang"]["id"], erika.chats[cid]["messages"][-1]["anhang"]["id"])
        self.assertEqual(sum(bool(m.get("anhang")) for m in max_.chats[cid]["messages"]), 1)

    def test_what_is_no_message_is_said(self):
        self.limit(count=1)
        erika, max_, cid = self.pair()
        self.write(erika, cid, "a")
        mid = erika.chats[cid]["messages"][-1]["mid"]
        with self.no_room(max_.device_id):
            for emoji in ("👍", "❤️", "😂", "👎"):
                erika.react(cid, mid, emoji)
            lines = [m["text"] for m in erika.chats[cid]["messages"] if "voll" in m.get("text", "")]
            self.assertEqual(lines, ["Das Postfach von max ist voll. Was du hier änderst, kommt dort gerade nicht an."])
            self.assertEqual(len(erika.profiles["ohne_schluessel"]), 2)

    def test_deleted_or_called_back_meanwhile(self):
        self.limit(count=1)
        erika, max_, cid = self.pair()
        with self.no_room(max_.device_id):
            self.write(erika, cid, *"abc")
            erika.unsend(cid, erika.chats[cid]["messages"][-2]["mid"])
        self.rounds(erika, max_)
        self.assertEqual(self.texts(max_, cid), ["a", "c"])
        self.assertEqual(erika.profiles["nicht_gepasst"], [])

    def test_a_long_gap(self):
        """The core reads nothing that lies more than 1000 packets of one sender ahead: new keys come before."""
        self.limit(count=1)
        change = mock.patch.object(fern, "MOST_MISSED", 5)
        change.start()
        self.addCleanup(change.stop)
        erika, max_, otto = (self.person(n) for n in ("erika", "max", "otto"))
        cid = erika.start(["max", "otto"], "Verein")
        max_.fetch(), otto.fetch(), erika.fetch()
        with self.no_room(max_.device_id):
            before = erika.device.turn(bytes.fromhex(cid))[1]
            self.write(erika, cid, *"abcdefgh")
            erika.fetch()
            self.assertEqual(erika.device.turn(bytes.fromhex(cid))[1], before + 1)
            self.assertLess(max(erika.chats[cid]["luecken"].values()), 5)
        self.rounds(erika, max_, otto)
        for reader in (max_, otto):
            self.assertEqual(self.texts(reader, cid), list("abcdefgh"))

    def test_two_are_full_and_one_has_room_again(self):
        """Findings of Jean-Marie: whoever has room again waits for nobody."""
        self.limit(count=2)
        erika, max_, otto = (self.person(n) for n in ("erika", "max", "otto"))
        cid = erika.start(["max", "otto"], "Verein")
        max_.fetch(), otto.fetch(), erika.fetch()
        with self.no_room(max_.device_id):
            with self.no_room(max_.device_id, otto.device_id):
                for text in "abcdefgh":
                    try:
                        erika.send(cid, text)
                    except test_account.LiChatError as error:
                        self.assertIn("max, otto", str(error))
            self.later(erika)
            erika.fetch(), otto.fetch()
            self.assertEqual(self.texts(otto, cid), list("abcdefgh"))
            self.assertEqual(self.write(erika, cid, "i"), ["i"])          # says max only
            otto.fetch()
            self.assertEqual(self.texts(otto, cid), list("abcdefghi"))
        self.rounds(erika, max_, otto)
        for reader in (max_, otto):
            self.assertEqual(self.texts(reader, cid), list("abcdefghi"))

    def test_what_goes_to_one_only_is_a_gap_for_the_others(self):
        self.limit(count=1)
        change = mock.patch.object(fern, "MOST_MISSED", 5)
        change.start()
        self.addCleanup(change.stop)
        erika, max_, otto = (self.person(n) for n in ("erika", "max", "otto"))
        cid = erika.start(["max", "otto"], "Verein")
        max_.fetch(), otto.fetch(), erika.fetch()
        with self.no_room(max_.device_id):
            self.write(erika, cid, *"abc")
            erika._close_gaps(cid)
            for text in "defghijklmno":
                erika.chats[cid].pop("luecken", None)        # only what comes now counts
                self.write(erika, cid, text)
            otto.fetch()
        before, seen, real = erika.device.turn(bytes.fromhex(cid))[1], [], erika._count_missed
        erika.chats[cid].pop("luecken", None)
        with mock.patch.object(fern, "MOST_KEPT", 1000), mock.patch.object(erika, "_count_missed", lambda c, d: (real(c, d), seen.append(max(erika.chats[c]["luecken"].values(), default=0)))):
            self.rounds(erika, max_, otto)
        self.assertGreater(erika.device.turn(bytes.fromhex(cid))[1], before + 1)
        self.assertLessEqual(max(seen), 5, "looked at within the round, not only after it")
        self.write(erika, cid, "z")
        max_.fetch(), otto.fetch()
        for reader in (max_, otto):
            self.assertEqual(self.texts(reader, cid), [*"abcdefghijklmno", "z"])

    def test_whoever_lacks_it_is_taken_out(self):
        self.limit(count=1)
        erika, max_, otto = (self.person(n) for n in ("erika", "max", "otto"))
        alone, group = erika.start(["max"], "Zu zweit"), erika.start(["max", "otto"], "Verein")
        max_.fetch(), otto.fetch(), erika.fetch()
        with self.no_room(max_.device_id):
            self.write(erika, alone, "a", "b"), self.write(erika, group, "c")
            erika.remove(alone, ["max"]), erika.remove(group, ["max"])
            self.later(erika)
            erika.fetch(), erika.resend_failed()
            self.assertEqual(self.states(erika, alone)["b"], "fehler", "nobody has it")
            self.assertNotEqual(self.states(erika, group)["c"], "fehler", "otto has it")
            with self.assertRaises(test_account.LiChatError) as said:
                erika.retry(alone, erika.chats[alone]["messages"][[m.get("text") for m in erika.chats[alone]["messages"]].index("b")]["mid"])
            self.assertIn("max ist nicht mehr in diesem Gespräch", str(said.exception))

    def test_tapped_asks_at_once(self):
        self.limit(count=1)
        erika, max_, cid = self.pair()
        with self.no_room(max_.device_id):
            self.write(erika, cid, "a", "b")
        erika.retry(cid, erika.chats[cid]["messages"][-1]["mid"])           # no pause waited for
        max_.fetch()
        self.assertEqual(self.texts(max_, cid), ["a", "b"])

    def test_the_limit_for_tests(self):
        self.assertEqual([fern.most(t) for t in (None, "", "5", "5,20000", "0", "x,y")],
                         [(1000, 12 << 20), (1000, 12 << 20), (5, 12 << 20), (5, 20000), (1000, 12 << 20), (1000, 12 << 20)])


if __name__ == "__main__":
    unittest.main()
