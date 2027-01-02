"""Card f0e9923d: messages by sound. The room is a list of samples between two accounts – real tones out of the core, no
loudspeaker, no microphone, invented people. Waiting times are cut down to a hundredth."""
import random
import threading
import unittest
from array import array

import gi

gi.require_version("Gst", "1.0")
from gi.repository import GLib  # noqa: E402

import nie_echt  # noqa: E402,F401  never the real camera or microphone
import test_account  # noqa: E402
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
            setattr(koppler, n, max(5, ms // 20))          # shorter, but making and hearing the tones takes as long as ever (53f106f7)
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

    def run_until(self, ready, seconds=60):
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

    def test_hearing_and_sending_at_the_same_time(self):
        """979edf68: the microphone's thread is in the core while „Senden“ is clicked."""
        cid, max_, erika = self.pair()
        core, sound = max_.sound_open(cid), erika.sound_send(cid, "x" * 60, erika.sound_open(cid))["parts"][0] + HISS
        over, wrong = threading.Event(), []

        def hears():
            try:
                while not over.is_set():
                    for i in range(0, len(sound), 9600):
                        core.hoeren(sound[i:i + 9600])
            except RuntimeError as error:
                wrong.append(error)
        ear = threading.Thread(target=hears)
        ear.start()
        try:
            for _ in range(200):
                core.epoche()
                core.senden(1, b"Hallo")
        except RuntimeError as error:
            wrong.append(error)
        finally:
            over.set()
            ear.join()
        self.assertEqual(wrong, [])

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
        self.assertIn("Zwei Minuten war es still", a.said[-1])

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

    def test_only_when_on(self):
        cid, max_, erika = self.pair()
        self.person("paul")
        group = max_.start(["erika", "paul"], title="Team")
        self.assertTrue(max_.sound_possible(group))
        self.assertFalse(max_.sound_possible(group, "funk"), "Bluetooth und Licht nur zu zweit")
        self.assertRaises(LiChatError, max_.sound_open, group, "funk")
        core = max_.sound_open(cid)
        for bad in ("", "x" * 301, "🙂" * 200):
            self.assertRaises(LiChatError, max_.sound_send, cid, bad, core)
        max_.add(cid, ["paul"])                        # changed while it is open
        self.assertRaises(LiChatError, max_.sound_send, cid, "Hallo", core)
        max_.set_sound_on(False)
        self.assertFalse(max_.sound_possible(cid))


class Clock:
    """GLib's timers without waiting: a second is as long as the work in it."""
    def __init__(self):
        self.now, self.due, self.n = 0, {}, 0

    def timeout_add(self, ms, what):
        self.n += 1
        self.due[self.n] = (self.now + ms, ms, what)
        return self.n

    def source_remove(self, n):
        self.due.pop(n, None)

    def tick(self, ms):
        self.now += ms
        while True:
            late = min(((at, n) for n, (at, _ms, _w) in self.due.items() if at <= self.now), default=None)
            if late is None:
                return
            _at, ms_, what = self.due.pop(late[1])
            if what():
                self.due[late[1]] = (self.now + ms_, ms_, what)


class Hall:
    """A room in real time: every microphone hears the sum of what sounds, 100 ms at a time, and nothing while its own device sounds."""
    PIECE = 9600

    def __init__(self, clock):
        self.clock, self.sides, self.played = clock, [], []
        self.over = 0                                    # how long two sounded at once
        self.lose = lambda n, side: False                 # whether this side hears nothing of the n-th sound

    def side(self, name):
        side = Spot(self, name)
        self.sides.append(side)
        return side

    def tick(self):
        air = {}
        for side in self.sides:
            if side.sound is not None:
                n, pcm, at = side.sound
                air[side] = (n, array("h", pcm[at:at + self.PIECE].ljust(self.PIECE, b"\0")))
                side.sound = (n, pcm, at + self.PIECE)
        self.over += sum(any(piece) for _n, piece in air.values()) > 1
        for side in self.sides:
            if side.core is None or side.deaf:
                continue
            loud = [piece for other, (n, piece) in air.items() if other is not side and not self.lose(n, side)]
            mixed = loud[0] if len(loud) == 1 else array("h", (max(-32768, min(32767, sum(v))) for v in zip(*loud))) if loud else array("h", bytes(self.PIECE))
            events = side.core.hoeren(mixed.tobytes())
            if events:
                side.heard(events)
        for side in self.sides:
            if side.sound is not None and side.sound[2] >= len(side.sound[1]):
                side.sound, done = None, side.done
                done(None)
        self.clock.tick(100)


class Spot:
    def __init__(self, hall, name):
        self.hall, self.name, self.core, self.deaf, self.sound = hall, name, None, False, None
        self.slow = lambda: 0                        # ms until this loudspeaker begins

    def start(self, heard, over, level, seconds=None, ear=None):
        self.core, self.heard = ear, heard

    def play(self, pcm, done):
        self.done, self.sound = done, (len(self.hall.played), bytes(self.slow() * 96) + koppler.ton.QUIET * 2 + bytes(pcm) + koppler.ton.QUIET, 0)
        self.hall.played.append((self.hall.clock.now, self.name))

    def stop(self):
        if self.sound is None or self.core is not None:
            self.core = None
        self.sound = None


class Gruppe(Koppler):
    """68425a40: several people in one room, with the real waiting times."""
    for _name in [n for n in dir(Koppler) if n.startswith("test_")]:
        locals()[_name] = None

    def setUp(self):
        super().setUp()
        for n, ms in self.times.items():
            setattr(koppler, n, ms)
        self.clock = Clock()
        koppler.GLib, self.glib = self.clock, koppler.GLib
        self.addCleanup(setattr, koppler, "GLib", self.glib)
        self.hall = Hall(self.clock)
        random.seed(1)

    def people(self, *names):
        all_ = [self.person(n) for n in names]
        cid = all_[0].start(list(names[1:]), title="Ausflug")
        for _ in range(2):
            for one in all_:
                one.fetch()
        return cid, all_

    def talks(self, cid, accounts):
        out = []
        for account in accounts:
            side, said, news = self.hall.side(account.username), [], []
            talk = koppler.Talk(account, cid, lambda t, busy, said=said: said.append(t), news.extend, said.append, lambda job: job(), player=side, ear=side)
            talk.said, talk.got = said, news
            talk.open()
            self.addCleanup(talk.close)
            out.append(talk)
        return out

    def quiet(self, talks, seconds=240, still_for=30):
        """Until nobody does anything any more."""
        begun, still = self.clock.now, 0
        while still < still_for:
            self.assertLess(self.clock.now - begun, seconds * 1000, [t.said[-3:] for t in talks])
            self.hall.tick()
            still = 0 if any(t.busy and t.core for t in talks) else still + 1
        return (self.clock.now - begun) / 1000

    def test_everybody_answers_in_turn(self):
        cid, people = self.people("max", "erika", "moritz", "paul")
        back = [self.offline(p) for p in people]
        talks = self.talks(cid, people)
        talks[0].send("Treffen um acht am Bahnhof")
        said = next(t for t in talks[0].said if t.startswith("Wird gesendet"))
        seconds = self.quiet(talks)
        self.assertEqual(talks[0].said[-1], "Bestätigung gehört: erika, moritz, paul.")
        for one, talk in zip(people[1:], talks[1:]):
            self.assertEqual(self.texts(one, cid), ["Treffen um acht am Bahnhof"])
            self.assertEqual(one.chats[cid]["messages"][-1]["from"], "max")
            self.assertEqual(talk.said[-1], "Nachricht empfangen und bestätigt.")
        self.assertEqual(len(self.hall.played), 4, "eine Nachricht, drei Bestätigungen, keine übereinander")
        most = int(said.split("bis zu ")[1].split()[0])
        self.assertLess(seconds - 3, most, "so lange wie angesagt")
        self.assertGreater(seconds - 3, most * 0.5)
        print(f"Vier Personen: {seconds - 3:.0f} s, angesagt: {said}")
        # no ticks for it: „Zugestellt“ comes over the network
        mine = people[0].chats[cid]["messages"][-1]
        self.assertNotIn("ton_da", mine)
        self.assertNotEqual(people[0].tick(cid, mine)[0], "zugestellt")
        for undo in back:
            undo()
        people[0].resend_failed()
        for one in people[1:]:
            one.fetch()
            self.assertEqual(self.texts(one, cid), ["Treffen um acht am Bahnhof"], "nur einmal")

    def test_loudspeakers_that_take_their_time(self):
        """Up to 0.7 s later than asked, another every time: still nobody sounds over somebody else."""
        cid, people = self.people("max", "erika", "moritz", "paul", "emil")
        talks = self.talks(cid, people)
        for t in talks:
            t.player.slow = lambda: random.randrange(0, 700, 10)
        for n in range(12):
            listening = random.sample(range(1, 5), 3)
            for i in range(1, 5):
                talks[i].player.deaf = i not in listening
            talks[0].send(f"Nummer {n}")
            self.quiet(talks)
            self.assertEqual(talks[0].said[-1], f"Bestätigung gehört: {', '.join(sorted(people[i].username for i in listening))}. Alle anderen bekommen sie über das Netz.")
        self.assertEqual(self.hall.over, 0, "nie zwei zugleich")

    def test_who_does_not_listen_costs_little(self):
        cid, people = self.people("max", "erika", "moritz", "paul", "emil", "frida")
        talks = self.talks(cid, [people[0], people[3]])
        talks[0].send("Hallo")
        most = int(next(t for t in talks[0].said if t.startswith("Wird gesendet")).split("bis zu ")[1].split()[0])
        self.assertLess(self.quiet(talks) - 3, most, "auch wenn Paul als Letzter an der Reihe ist")
        self.assertEqual(talks[0].said[-1], "Bestätigung gehört: paul. Alle anderen bekommen sie über das Netz.")

    def test_missing_parts_sound_once_for_all(self):
        cid, people = self.people("max", "erika", "moritz")
        for lost in ({"erika"}, {"erika", "moritz"}):
            self.hall.played.clear()
            self.hall.sides.clear()
            talks = self.talks(cid, people)
            text = f"Eine lange Nachricht an {len(lost)}, die in mehreren Teilen klingt. " * 4
            parts, real = [], talks[0].player.play
            talks[0].player.play = lambda pcm, done, real=real, parts=parts: (parts.append(len(pcm)), real(pcm, done))
            # the ear is shut for the first five seconds: the first part is gone
            began = self.clock.now
            self.hall.lose = lambda n, side, lost=lost, began=began: n == 0 and side.name in lost and self.clock.now < began + 5000
            talks[0].send(text)
            self.quiet(talks)
            self.assertEqual(talks[0].said[-1], "Bestätigung gehört: erika, moritz.")
            for one in people[1:]:
                self.assertEqual(self.texts(one, cid)[-1], text.strip())
            self.assertEqual(len(parts), 2)
            self.assertLess(parts[1], parts[0] * 0.7, "nur der fehlende Teil")
            for t in talks:
                t.close()

    def test_two_begin_at_the_same_moment(self):
        """Loudspeakers begin up to 0.6 s apart. Neither hears the other's first try, and the others may hear neither."""
        cid, people = self.people("max", "erika", "moritz", "paul")
        for n in range(20):
            talks = self.talks(cid, people)
            for t in talks:
                t.player.slow = lambda: random.randrange(0, 600, 10)
            both = (f"Von Max {n}", f"Von Erika {n}")
            before = len(self.hall.played)
            talks[0].send(both[0]), talks[1].send(both[1])
            self.quiet(talks, still_for=150)
            self.assertEqual(self.hall.played[before][0], self.hall.played[before + 1][0], "wirklich gleichzeitig")
            for one in people:
                self.assertEqual(sorted(self.texts(one, cid)[-2:]), sorted(both), (n, one.username))
            self.assertTrue(any("Bestätigung gehört: erika, moritz, paul." == s for s in talks[0].said), talks[0].said[-6:])
            for t in talks:
                t.close()
            self.hall.sides.clear()

    def test_who_was_here_and_heard_nothing_gets_it_once_more(self):
        cid, people = self.people("max", "erika", "moritz")
        talks = self.talks(cid, people)
        talks[1].send("Bin da")
        self.quiet(talks)
        first = len(self.hall.played)
        self.hall.lose = lambda n, side: n == first and side.name == "erika"
        talks[0].send("Hallo")
        self.quiet(talks)
        self.assertEqual(talks[0].said[-1], "Bestätigung gehört: erika, moritz.")
        self.assertEqual(self.texts(people[1], cid), ["Bin da", "Hallo"])
        # gone for good: one more try, after that it is not waited for
        talks[1].close()
        for want in (4, 2):                              # two tries, each answered by Moritz – then only one
            before = len(self.hall.played)
            talks[0].send(f"Noch {want}")
            self.quiet(talks)
            self.assertEqual(talks[0].said[-1], "Bestätigung gehört: moritz. Alle anderen bekommen sie über das Netz.")
            self.assertEqual(len(self.hall.played) - before, want)

    def test_a_second_device_answers_but_is_named_once(self):
        cid, people = self.people("max", "erika", "moritz")
        second = test_account.Devices.link(self, people[1])
        for _ in range(2):
            for one in (*people, second):
                one.fetch()
        talks = self.talks(cid, [*people, second])
        talks[0].send("Hallo")
        self.quiet(talks)
        self.assertEqual(talks[0].said[-1], "Bestätigung gehört: erika, moritz.")
        self.assertEqual(len(self.hall.played), 4)
        # Erika sends: her own second device keeps out of it
        self.hall.played.clear()
        talks[1].send("Ich auch")
        self.quiet(talks)
        self.assertEqual(talks[1].said[-1], "Bestätigung gehört: max, moritz.")
        self.assertEqual(len(self.hall.played), 3)

    def test_taken_out_while_it_sounds(self):
        cid, people = self.people("max", "erika", "moritz", "paul")
        talks = self.talks(cid, people)
        talks[0].send("Geheimnis")
        for _ in range(10):
            self.hall.tick()
        people[0].remove(cid, ["paul"])
        for one in people:
            one.fetch()
        self.quiet(talks)
        self.assertNotIn("paul", talks[0].said[-1])
        self.assertRaises(LiChatError, talks[0].send, "Paul hört nicht mehr mit")
        for t in talks[:3]:
            t.close()
        self.hall.sides = [s for s in self.hall.sides if s.name == "paul"]
        again = self.talks(cid, people[:3])
        before = len(self.texts(people[3], cid))
        again[0].send("Ohne Paul")
        self.quiet(again)
        self.assertEqual(again[0].said[-1], "Bestätigung gehört: erika, moritz.")
        self.assertEqual(len(self.texts(people[3], cid)), before)

    def test_somebody_does_not_know_the_third_person_yet(self):
        """Max took Paul in, Erika has not heard of it: for her it is still a conversation with one person."""
        max_, erika = self.person("max"), self.person("erika")
        self.person("paul")
        cid = max_.start(["erika"])
        for _ in range(2):
            erika.fetch(), max_.fetch()
        max_.add(cid, ["paul"])
        talks = self.talks(cid, [max_, erika])
        talks[0].send("Hallo")
        self.quiet(talks)
        self.assertEqual(self.texts(erika, cid), ["Hallo"])
        self.assertEqual(talks[0].said[-1], "Bestätigung gehört: erika. Alle anderen bekommen sie über das Netz.")

    def test_a_recording_and_too_many_people(self):
        cid, people = self.people("max", "erika", "moritz")
        core = people[0].sound_open(cid)
        out = people[0].sound_send(cid, "Hallo", core)
        ear = people[1].sound_open(cid)
        heard = [e for i in range(0, len(out["parts"][0] + HISS), 9600) for e in ear.hoeren((out["parts"][0] + HISS)[i:i + 9600]) if e[0] == "nachricht"][0]
        self.assertTrue(people[1].sound_received(cid, *heard[1:]))
        self.assertIsNone(people[1].sound_received(cid, *heard[1:]))
        for bad in ("x" * 301, "🙂" * 160):
            self.assertRaises(LiChatError, people[0].sound_send, cid, bad, core)
        self.assertFalse(people[0].sound_too_many(cid))
        others = [self.person(n).username for n in ("paul", "emil", "frida", "greta", "hanna", "ida")]
        people[0].add(cid, others)
        self.assertTrue(people[0].sound_too_many(cid))
        self.assertFalse(people[0].sound_possible(cid))
        self.assertRaises(LiChatError, people[0].sound_open, cid)
        people[0].fetch()
        self.assertEqual(people[0].profiles["koppler"][cid]["epochen"], [])


if __name__ == "__main__":
    unittest.main()
