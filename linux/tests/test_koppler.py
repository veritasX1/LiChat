"""Card f0e9923d: messages by sound. The room is a list of samples between two accounts – real tones out of the core, no
loudspeaker, no microphone, invented people. Waiting times are cut down to a hundredth."""
import unittest

import gi

gi.require_version("Gst", "1.0")
from gi.repository import GLib  # noqa: E402

from test_account import Base  # noqa: E402

from lichat import koppler  # noqa: E402
from lichat.account import Account, LiChatError  # noqa: E402

HISS = bytes(96000)


class Room:
    def __init__(self):
        self.sides, self.played, self.lose = [], [], lambda n, pcm: pcm

    def side(self):
        side = Side(self)
        self.sides.append(side)
        return side


class Side:
    """Loudspeaker and microphone of one device."""

    def __init__(self, room):
        self.room, self.core, self.deaf, self.heard = room, None, False, None

    def start(self, heard, over, level, seconds=None, ear=None):
        self.core, self.heard = ear, heard

    def play(self, pcm, done):
        n = len(self.room.played)
        self.room.played.append((self, pcm))
        pcm = self.room.lose(n, pcm)

        def sounded():
            for other in self.room.sides:
                if other is not self and other.core and not other.deaf and pcm:
                    events = [e for i in range(0, len(pcm + HISS), 9600) for e in other.core.hoeren((pcm + HISS)[i:i + 9600])]
                    if events:
                        other.heard(events)
            done(None)
            return False
        GLib.idle_add(sounded)

    def stop(self):
        self.core = None


class Koppler(Base):
    def setUp(self):
        super().setUp()
        self.times = {n: getattr(koppler, n) for n in ("ANSWER_MS", "PART_MS", "WAIT_MS")}
        for n, ms in self.times.items():
            setattr(koppler, n, max(5, ms // 100))
        self.room = Room()

    def tearDown(self):
        for n, ms in self.times.items():
            setattr(koppler, n, ms)
        super().tearDown()

    def pair(self):
        max_, erika = self.person("max"), self.person("erika")
        cid = max_.start(["erika"])
        for _ in range(2):
            erika.fetch(), max_.fetch()
        max_.set_sound_on(True), erika.set_sound_on(True)
        return cid, max_, erika

    def talk(self, account, cid):
        side, said, news = self.room.side(), [], []
        talk = koppler.Talk(account, cid, lambda t, busy: said.append(t), news.extend, said.append, lambda job: job(), player=side, ear=side)
        talk.said, talk.got = said, news
        talk.open()
        self.addCleanup(talk.close)
        return talk

    def run_until(self, ready, seconds=20):
        context, end = GLib.MainContext.default(), GLib.get_monotonic_time() + seconds * 1_000_000
        while not ready() and GLib.get_monotonic_time() < end:
            context.iteration(False)
        self.assertTrue(ready())

    def texts(self, account, cid):
        return [m["text"] for m in account.chats[cid]["messages"] if m.get("from")]

    def offline(self, account):
        real = account.server.call

        def down(*_a, **_k):
            raise LiChatError("Keine Verbindung zum Server")
        account.server.call = down
        return lambda: setattr(account.server, "call", real)

    def test_without_a_network_both_ways_and_once_with_it(self):
        cid, max_, erika = self.pair()
        back = [self.offline(max_), self.offline(erika)]
        a, b = self.talk(max_, cid), self.talk(erika, cid)
        long = "Grüße aus dem Funkloch 🙂 – wir treffen uns um acht am Bahnhof, Gleis 3. " * 4
        a.send(long[:300])
        self.run_until(lambda: "Angekommen." in a.said)
        self.assertEqual(self.texts(erika, cid), [long[:300].strip()])
        self.assertEqual([n["text"] for n in b.got], [long[:300].strip()])
        mine = max_.chats[cid]["messages"][-1]
        self.assertEqual(max_.tick(cid, mine)[0], "zugestellt")
        self.assertTrue(mine["ton"] and erika.chats[cid]["messages"][-1]["ton"])
        b.send("Bin da")
        self.run_until(lambda: "Angekommen." in b.said)
        a.close(), b.close()
        [f() for f in back]
        max_.resend_failed(), erika.resend_failed()
        for _ in range(2):
            max_.fetch(), erika.fetch()
        for p in (max_, erika):
            self.assertEqual(self.texts(p, cid), [long[:300].strip(), "Bin da"])
        self.assertEqual(max_.chats[cid]["messages"][-2]["status"], "gesendet")

    def test_lost_parts_sound_again(self):
        cid, max_, erika = self.pair()
        a, b = self.talk(max_, cid), self.talk(erika, cid)
        text = "x" * 290
        self.room.lose = lambda n, pcm: pcm[len(pcm) // 2:] if n == 0 else pcm        # the first parts drown in noise
        a.send(text)
        self.run_until(lambda: "Angekommen." in a.said)
        self.assertEqual(self.texts(erika, cid), [text])
        self.assertLess(len(self.room.played[2][1]), len(self.room.played[0][1]), "nur was fehlte")

    def test_a_lost_answer_is_said_again_and_shown_once(self):
        cid, max_, erika = self.pair()
        a, b = self.talk(max_, cid), self.talk(erika, cid)
        self.room.lose = lambda n, pcm: b"" if n == 1 else pcm
        a.send("Hallo")
        self.run_until(lambda: "Angekommen." in a.said)
        self.assertEqual(self.texts(erika, cid), ["Hallo"])

    def test_nobody_there(self):
        cid, max_, erika = self.pair()
        a = self.talk(max_, cid)
        a.send("Hallo")
        self.assertRaises(LiChatError, a.send, "Noch eine")
        self.run_until(lambda: any("Keine Bestätigung" in s for s in a.said))
        self.assertEqual(len(self.room.played), koppler.TRIES)
        erika.fetch()
        self.assertEqual(self.texts(erika, cid), ["Hallo"], "über das Netz")

    def test_quiet_minutes_only_when_nothing_happens(self):
        """Michelle 26.12.: the microphone closed between two parts of a message."""
        cid, max_, erika = self.pair()
        a = self.talk(max_, cid)
        first = a.timers["ruhe"]
        a._heard([("teil", 1, b"x" * 32, 0, 1, 3, False)])
        self.assertNotEqual(a.timers["ruhe"], first)
        self.assertTrue(a.busy)
        self.addCleanup(setattr, koppler, "REST_S", koppler.REST_S)
        koppler.REST_S, koppler.PART_MS = 0.02, 200
        a._heard([("teil", 1, b"x" * 32, 0, 1, 3, False)])
        GLib.usleep(60_000)
        while GLib.MainContext.default().iteration(False):
            pass
        self.assertIsNotNone(a.core, "mitten im Empfang bleibt es offen")
        self.run_until(lambda: a.core is None)
        self.assertIn("Zwei Minuten Ruhe", a.said[-1])

    def test_the_first_tones_keep_it_open(self):
        """Michelle 26.12.: a message begun three seconds before the two minutes were over was cut off."""
        cid, max_, erika = self.pair()
        a, b = self.talk(max_, cid), self.talk(erika, cid)
        sound = max_.sound_send(cid, "x" * 100, a.core)["parts"][0]
        events = []
        for i in range(0, 96000 * 2, 9600):                      # two seconds: far from a whole part
            events += b.core.hoeren(sound[i:i + 9600])
        self.assertEqual(events, [("ton", True)])
        b._heard(events)
        self.assertTrue(b.busy)
        self.assertRaises(LiChatError, b.send, "dazwischen")
        self.addCleanup(setattr, koppler, "REST_S", koppler.REST_S)
        koppler.REST_S = 0.01
        b.rest()
        GLib.usleep(30_000)
        while GLib.MainContext.default().iteration(False):
            pass
        self.assertIsNotNone(b.core)
        events = [e for i in range(96000 * 2, len(sound + HISS), 9600) for e in b.core.hoeren((sound + HISS)[i:i + 9600])]
        self.assertEqual([e[0] for e in events], ["ton", "nachricht"])
        b._heard(events)
        self.assertEqual(self.texts(erika, cid), ["x" * 100])

    def test_closed_in_the_middle_it_goes_over_the_network(self):
        cid, max_, erika = self.pair()
        a = self.talk(max_, cid)
        a.send("Hallo")
        a.close()
        erika.fetch()
        self.assertEqual(self.texts(erika, cid), ["Hallo"])

    def test_a_recording_played_again_changes_nothing(self):
        cid, max_, erika = self.pair()
        a, b = self.talk(max_, cid), self.talk(erika, cid)
        a.send("Hallo")
        self.run_until(lambda: "Angekommen." in a.said)
        a.close(), b.close()
        erika.chats[cid]["messages"].clear()          # even when the message itself is gone
        erika.save()
        reopened = Account(erika.folder)
        c, thief = self.talk(reopened, cid), self.room.side()
        done = []
        thief.play(self.room.played[0][1], done.append)
        self.run_until(lambda: done)
        self.run_until(lambda: not c.busy)
        self.assertEqual(self.texts(reopened, cid), [])
        self.assertEqual(c.got, [])

    def test_one_side_missed_a_change_of_the_group(self):
        cid, max_, erika = self.pair()
        max_._change(cid, lambda: {
            "commit": max_.device.update_keys(bytes.fromhex(cid)), "rest": max_.targets(cid), "roster": dict(max_.chats[cid]["roster"])})
        max_.fetch()
        a, b = self.talk(max_, cid), self.talk(erika, cid)
        b.send("Ich weiß von nichts")                  # the old epoch: its key was kept
        self.run_until(lambda: "Angekommen." in b.said)
        self.assertIn("Ich weiß von nichts", self.texts(max_, cid))

    def change(self, account, cid):
        account._change(cid, lambda: {
            "commit": account.device.update_keys(bytes.fromhex(cid)), "rest": account.targets(cid), "roster": dict(account.chats[cid]["roster"])})
        account.fetch()

    def test_the_newer_side_finds_the_older_epoch(self):
        """68425a40: Max knows two changes more than Erika, both without a network."""
        cid, max_, erika = self.pair()
        for account in (max_, erika):
            account._keep_sound_keys()
        self.change(max_, cid)
        self.change(max_, cid)
        back = [self.offline(max_), self.offline(erika)]
        a, b = self.talk(max_, cid), self.talk(erika, cid)
        self.assertEqual(len(max_.profiles["koppler"][cid]["epochen"]), 3)
        a.send("Hörst du mich?")
        self.run_until(lambda: "Angekommen." in a.said)
        self.assertEqual(self.texts(erika, cid), ["Hörst du mich?"])
        b.send("Ja")
        self.run_until(lambda: "Angekommen." in b.said)
        played = len(self.room.played)
        a.send("Gut")
        self.run_until(lambda: self.texts(erika, cid)[-1] == "Gut" and a.said[-1] == "Angekommen.")
        self.assertEqual(len(self.room.played) - played, 2, "gleich im richtigen Stand: einmal gesendet, einmal bestätigt")
        a.close(), b.close()
        [f() for f in back]
        max_.resend_failed(), erika.resend_failed()
        for _ in range(3):
            max_.fetch(), erika.fetch()
        for p in (max_, erika):
            self.assertEqual(self.texts(p, cid), ["Hörst du mich?", "Ja", "Gut"])

    def test_old_keys_go_after_a_week_and_with_a_device(self):
        cid, max_, erika = self.pair()
        max_._keep_sound_keys()
        self.change(max_, cid)
        mine = max_.profiles["koppler"][cid]
        self.assertEqual(len(mine["epochen"]), 2)
        new, old = mine["epochen"]
        core = max_.sound_open(cid)
        mid = max_.sound_send(cid, "Hallo", core)["mid"]
        first = max_.sound_again(cid, mid, core, old["epoche"])
        self.assertEqual(max_.sound_again(cid, mid, core, old["epoche"])["counter"], first["counter"] + len(first["parts"]))
        forgotten = mine["zaehler"].pop(str(old["epoche"]))             # what 1.0.28 left behind: how far it had come is unknown
        self.assertRaises(LiChatError, max_.sound_again, cid, mid, core, old["epoche"])
        self.assertEqual(max_.sound_send(cid, "Hallo", core)["epochs"], [new["epoche"]])
        mine["zaehler"][str(old["epoche"])] = forgotten
        kept = dict(old, geraete=dict(old["geraete"]))
        old["geraete"]["ab" * 32] = "erika"                              # a device that is not in the conversation any more
        self.assertRaises(LiChatError, max_.sound_again, cid, mid, core, old["epoche"])
        self.assertEqual([e["epoche"] for e in mine["epochen"]], [new["epoche"]])
        mine["epochen"].append(dict(kept, vorbei=kept["vorbei"] - 8 * 86400))
        max_._keep_sound_keys()
        self.assertEqual([e["epoche"] for e in mine["epochen"]], [new["epoche"]])

    def test_offered_from_the_start(self):
        max_, erika = self.person("max"), self.person("erika")
        cid = max_.start(["erika"])
        self.assertTrue(max_.sound_possible(cid))
        max_.set_sound_on(False)
        self.assertFalse(Account(max_.folder).sound_possible(cid))

    def test_arrived_stays(self):
        cid, max_, erika = self.pair()
        a = self.talk(max_, cid)
        a.show("Angekommen.", False)
        a._heard([("ton", False)])
        self.assertEqual(a.said[-1], "Angekommen.")
        a._heard([("ton", True), ("ton", False)])
        self.assertEqual(a.said[-1], "Hört zu …")

    def test_counters_are_never_used_twice(self):
        cid, max_, erika = self.pair()
        core = max_.sound_open(cid)
        first = max_.sound_send(cid, "x" * 200, core)
        del core
        again = Account(max_.folder)                   # ended right after it was written down
        core = again.sound_open(cid)
        second = again.sound_send(cid, "y" * 200, core)
        self.assertEqual(second["counter"], first["counter"] + len(first["parts"]))
        again.set_sound_on(False)
        self.assertEqual(again.profiles["koppler"][cid]["epochen"], [])
        again.set_sound_on(True)
        self.assertEqual(again.sound_send(cid, "z", core)["counter"], second["counter"] + len(second["parts"]))

    def test_only_when_on_and_only_with_one_person(self):
        cid, max_, erika = self.pair()
        self.person("paul")
        group = max_.start(["erika", "paul"], title="Team")
        self.assertFalse(max_.sound_possible(group))
        self.assertRaises(LiChatError, max_.sound_open, group)
        max_._keep_sound_keys()
        self.assertNotIn(group, max_.profiles["koppler"])
        core = max_.sound_open(cid)
        for bad in ("", "x" * 301, "🙂" * 200):
            self.assertRaises(LiChatError, max_.sound_send, cid, bad, core)
        max_.add(cid, ["paul"])
        self.assertRaises(LiChatError, max_.sound_send, cid, "Hallo", core)
        max_.set_sound_on(False)
        self.assertFalse(max_.sound_possible(cid))


if __name__ == "__main__":
    unittest.main()
