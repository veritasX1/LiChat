"""Two computers call each other through the real line (1ce3a760): test tones instead of microphones, only on this computer."""

import contextlib
import io
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

os.environ.setdefault("LICHAT_MIKROFON", "audiotestsrc is-live=true wave=sine freq=440 volume=0.5")
os.environ.setdefault("LICHAT_LAUTSPRECHER", "level name=pegel interval=50000000 ! fakesink sync=true")
os.environ.setdefault("LICHAT_KAMERA", "videotestsrc is-live=true pattern=ball ! video/x-raw,width=1280,height=720,framerate=30/1")
sys.path.insert(0, str(Path(__file__).parent))

import nie_echt  # noqa: E402,F401  never the real camera or microphone
import gi  # noqa: E402

gi.require_version("Gst", "1.0")
from gi.repository import GLib, Gst  # noqa: E402

from lichat import account, anrufe, leitung, telefon  # noqa: E402,F401 – account first, anrufe is a part of it

WHY = leitung.possible()


class Air:
    """The two of them without a server: what one sends is there for the other at once."""

    def __init__(self):
        self.sides, self.log, self.ways = [], [], []

    def person(self, name):
        air, me = self, len(self.sides)

        class Account:
            def __init__(self):
                self.offer, self.ended, self.chats, self.lost = None, [], {}, None

            def display(self, who):
                return who

            def question(self, _cid):
                return None

            def phone_partner(self, _cid):
                return "Max" if name == "Erika" else "Erika"

            def tell(self, **news):
                air.log.append((me, news["phone"]))
                other, phone = air.sides[1 - me]
                if news["phone"] == "klingelt":
                    other.offer = news["sdp"]
                phone.heard(other, {"id": "1" * 16, "chat": "c", **news})
                return True

            def phone_relay(self):
                return None

            def phone_offer_relay(self, _id):
                return None

            def phone_call(self, _cid, sdp, relay=None, picture=None):
                air.sides[1 - me][0].picture = air.knows(picture)
                self.tell(phone="klingelt", sdp=air.bend(sdp))
                return "1" * 16

            def phone_now(self):
                return {"id": "1" * 16, "chat": "c", "with": self.phone_partner(""), "rest": 45}

            def phone_lost(self, _cid, _id):
                return self.lost

            def phone_offer(self, _id):
                return self.offer

            def phone_accept(self, _id, sdp, picture=None):
                return self.tell(phone="an", sdp=sdp, bild=air.knows(picture))

            def phone_offer_picture(self, _id):
                return self.picture

            def phone_camera(self, _id, on):
                return self.tell(phone="bild", an=on)

            def phone_decline(self, _id):
                return self.tell(phone="ab")

            def phone_ways(self, _id, ways):
                air.ways.append(ways)
                return self.tell(phone="weg", wege=ways)

            def phone_connected(self, _id):
                pass

            def phone_end(self, _id, failed=False, later=None):
                self.ended.append(failed)
                return later(lambda: self.tell(phone="ende")) if later else self.tell(phone="ende")
        account, lines = Account(), []

        def line(way, state, pictures=None, **more):
            lines.append(leitung.Line(way, state, pictures=pictures if air.lines_know(me) else None, **more))
            return lines[-1]
        phone = telefon.Telefon(lambda _call: None, line=line)
        self.sides.append((account, phone))
        return account, phone, lines

    bend = staticmethod(lambda sdp: sdp)
    knows = staticmethod(lambda picture: picture)
    lines_know = staticmethod(lambda _who: True)


ENDED = """
import sys, time
import gi
gi.require_version("Gdk", "4.0"); gi.require_version("Gst", "1.0")
import nie_echt
from lichat import account, anrufbild, leitung
seen = []
class Seen(anrufbild.Bild):
    def sample(self, sample):
        seen.append(1)
        super().sample(sample)
line = leitung.Line(lambda *_: None, lambda _s: None, pictures=(Seen(), anrufbild.Bild()))
line.fine = True
line.pipe.set_state(leitung.Gst.State.PLAYING)
assert line.camera(True)
until = time.monotonic() + 8
while len(seen) < 3 and time.monotonic() < until: time.sleep(0.01)
assert len(seen) >= 3, seen
print("Bilder laufen", flush=True)
raise SystemExit(3)
"""

CLOSED = """
import sys, threading, time
from pathlib import Path
from types import SimpleNamespace
from socketserver import ThreadingMixIn
from wsgiref.simple_server import WSGIRequestHandler, WSGIServer, make_server
import gi
gi.require_version("Gtk", "4.0"); gi.require_version("Adw", "1"); gi.require_version("Gst", "1.0")
from gi.repository import GLib
from lichat import anruf_view, telefon
from lichat.account import Account
from lichat_server.app import create_app
silent, app, asked = threading.Event(), create_app(sys.argv[1] + "/server"), []
def deaf(environ, start):
    if silent.is_set() and environ["REQUEST_METHOD"] == "POST":
        asked.append(environ["PATH_INFO"]); time.sleep(60)
    return app(environ, start)
class Many(ThreadingMixIn, WSGIServer): daemon_threads = True
class Quiet(WSGIRequestHandler):
    def log_message(self, *a): pass
httpd = make_server("127.0.0.1", 0, deaf, server_class=Many, handler_class=Quiet)
threading.Thread(target=httpd.serve_forever, daemon=True).start()
threading.Thread(target=GLib.MainLoop().run, daemon=True).start()
me, you = (Account.register(Path(sys.argv[1]) / n, f"http://127.0.0.1:{httpd.server_port}", app.store.create_invite(), n) for n in ("erika", "max"))
cid = me.start(["max"])
for _ in range(2):
    you.fetch(); you.send(cid, "Hallo"); me.fetch(); me.send(cid, "Hallo")
phone = telefon.Telefon(lambda call: None)
phone.call(me, cid)
end = time.monotonic() + 20
while not (phone.id and phone.now and phone.now.phase == "ruft"):
    assert time.monotonic() < end, phone.now
    time.sleep(0.05)
silent.set()
if sys.argv[2] == "vorher":
    phone.hang_up(); time.sleep(0.5)
window = SimpleNamespace(telefon=phone, screen_watch=None, phone_window=None, phone_quiet=lambda: None)
next(c for c in vars(anruf_view).values() if isinstance(c, type) and "phone_end" in vars(c)).phone_end(window)
assert asked == ["/v1/messages"], asked
print("zu", flush=True)
"""


@unittest.skipIf(WHY, WHY)
class Beenden(unittest.TestCase):
    def test_nothing_is_left_of_it(self):
        """Closed in a call, or right after one, while the server does not answer: the word gets its 4 seconds, then the process is gone."""
        for when in ("mitten", "vorher"):
            with self.subTest(when), tempfile.TemporaryDirectory() as folder:
                here = Path(__file__).parent
                run = subprocess.Popen([sys.executable, "-W", "ignore", "-c", CLOSED, folder, when], stdout=subprocess.PIPE, text=True,
                                       env={**os.environ, "PYTHONPATH": f"{here.parent}:{here.parent.parent / 'server'}"})
                try:
                    self.assertEqual(run.stdout.readline(), "zu\n")
                    self.assertEqual(run.wait(3), 0)
                finally:
                    run.kill()
                    run.wait()
                    run.stdout.close()

    @unittest.skipIf(WHY, WHY)
    def test_in_the_middle_of_the_pictures(self):
        """6bb0fb6e: a picture of the camera that came while Python went down crashed it."""
        for _ in range(5):
            done = subprocess.run([sys.executable, "-W", "ignore", "-c", ENDED], capture_output=True, text=True, timeout=30, cwd=Path(__file__).parent,
                                  env={**os.environ, "PYTHONPATH": os.pathsep.join(str(Path(p).resolve()) for p in sys.path if p)})
            self.assertIn("Bilder laufen", done.stdout, done.stderr[-800:])
            self.assertEqual((done.returncode, "Traceback" in done.stderr), (3, False), done.stderr[-800:])

    def test_one_by_one(self):
        """In the order they came, a failure stops nothing, and at the end nothing new."""
        seen, line = [], telefon.OneByOne("probe")
        for n in range(20):
            line.submit(seen.append, n)
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertTrue(line.submit(lambda: 1 / 0).wait(2))
        line.submit(seen.append, 20)
        line.shutdown()
        self.assertEqual(seen, list(range(21)))
        self.assertRaises(RuntimeError, line.submit, seen.append, 21)
        telefon.OneByOne("nie benutzt").shutdown()


@unittest.skipIf(WHY, WHY)
class Telefonieren(unittest.TestCase):
    def setUp(self):
        self.loop = GLib.MainLoop()
        threading.Thread(target=self.loop.run, daemon=True).start()
        self.air = Air()
        self.erika, self.here, self.lines = self.air.person("Erika")
        self.max, self.there, self.other = self.air.person("Max")

    def tearDown(self):
        self.here.close()
        self.there.close()
        time.sleep(0.3)
        self.loop.quit()

    def until(self, what, seconds=30):          # what comes late on a busy computer is no failure, what never comes is (53f106f7)
        end = time.monotonic() + seconds
        while not what():
            self.assertLess(time.monotonic(), end, (self.here.now, self.there.now, self.air.log))
            time.sleep(0.02)

    def loud(self, line):
        """How much comes out of the loudspeaker, in dB."""
        got, meter = [], line.pipe.get_by_name("pegel")
        meter.set_property("post-messages", True)

        def seen(_bus, message):
            if message.type == Gst.MessageType.ELEMENT and message.get_structure().get_name() == "level":
                got.append(message.get_structure().get_value("rms")[0])
            return Gst.BusSyncReply.DROP
        line.pipe.get_bus().set_sync_handler(seen)
        self.until(lambda: len(got) >= 12)
        line.pipe.get_bus().set_sync_handler(line._bus)
        return max(got[-6:])

    def hears(self, line, more, why="kein Ton"):
        """The sound comes through – at once or, on a busy computer, a little later."""
        end = time.monotonic() + 15
        while self.loud(line) <= more:
            self.assertLess(time.monotonic(), end, why)

    def begin(self, video=False, back=False):
        self.here.call(self.erika, "c", video)
        self.until(lambda: self.there.now and self.there.now.phase == "klingelt")
        self.assertEqual(self.other, [], "kein Mikrofon, bevor angenommen ist")
        self.assertNotIn((0, "weg"), self.air.log)
        self.there.accept(back)

    def test_talking(self):
        self.begin()
        began = time.monotonic()
        self.until(lambda: self.here.now.phase == "spricht" and self.there.now.phase == "spricht")
        print(f"verbunden nach {time.monotonic() - began:.1f} s")
        self.until(lambda: self.lines[0].ears and self.other[0].ears)
        ways = [w[2] for sent in self.air.ways for w in sent]
        self.assertTrue(ways and all(" udp " in w.lower() and " typ host" in w for w in ways), ways)
        found = self.lines[0].pipe.iterate_recurse()
        agents = [e.get_property("agent") for e in iter(lambda: found.next()[1], None) if e.get_factory() and e.get_factory().get_name() == "nicesrc"]
        self.assertTrue(agents and not any(a.get_property("upnp") for a in agents), "der Router wird nicht gefragt")
        time.sleep(1)
        self.hears(self.lines[0], -50)
        self.hears(self.other[0], -50)
        self.here.mute(True)
        time.sleep(1)
        self.assertLess(self.loud(self.other[0]), -60, "stumm heißt still")
        self.here.mute(False)
        self.here.hang_up()
        self.until(lambda: self.there.now is None or self.there.now.phase == "vorbei")
        self.assertEqual((self.erika.ended, self.max.ended), ([False], []))
        self.assertTrue(self.lines[0].closed and self.other[0].closed)

    def test_hung_up_without_a_network(self):
        """The window goes away all the same, and the other side hears of it once there is a network."""
        self.begin()
        self.until(lambda: self.here.now.phase == "spricht")
        net = threading.Event()
        self.here.farewell.submit(net.wait, 20)
        self.here.hang_up()
        self.until(lambda: self.here.now is None)
        self.assertEqual(self.erika.ended, [False])
        self.assertNotIn(self.there.now.phase, ("vorbei",))
        net.set()
        self.until(lambda: self.there.now is None or self.there.now.phase == "vorbei")

    def moves(self, picture):
        """New pictures keep coming."""
        old = picture.texture
        self.until(lambda: picture.texture is not None and picture.texture is not old)
        old = picture.texture
        self.until(lambda: picture.texture is not old)

    def talks(self):
        self.until(lambda: self.here.now.phase == "spricht" and self.there.now.phase == "spricht")

    def test_sound_does_not_wait_for_late_pictures(self):
        """A computer with too much to do sends its pictures late. The sound was held back with them, up to three seconds, most of it was
        thrown away on the way, and it stayed like that afterwards."""
        self.begin(video=True)
        self.talks()
        self.until(lambda: self.here.now.camera)
        self.moves(self.there.view)
        late = [True]

        def slow(_pad, _info):
            if late[0]:
                time.sleep(0.7)
            return Gst.PadProbeReturn.OK
        self.lines[0].pipe.get_by_name("bild").get_static_pad("sink").add_probe(Gst.PadProbeType.BUFFER, slow)
        end = time.monotonic() + 12
        while time.monotonic() < end:
            self.assertLess(max(map(abs, self.held(self.other[0]))), 50, "der Ton wartet auf die Bilder")
            time.sleep(0.25)
        late[0] = False
        self.hears(self.other[0], -50)

    @staticmethod
    def held(line):
        """By how many ms each stream that comes in is held back."""
        found = line.pipe.iterate_recurse()
        return [e.get_property("ts-offset") / 1e6 for e in iter(lambda: found.next()[1], None) if e.get_factory() and e.get_factory().get_name() == "rtpjitterbuffer"]

    def test_pictures(self):
        self.begin(video=True)
        self.talks()
        self.assertTrue(self.there.now.video and self.there.now.theirs and self.here.now.can and self.there.now.can)
        self.until(lambda: self.here.now.camera)
        self.moves(self.here.mine)
        self.moves(self.there.view)
        self.assertEqual((self.there.view.shape[0], self.there.view.shape[1]), (640, 360))
        self.assertFalse(self.there.now.camera or self.here.now.theirs)
        self.assertEqual((self.here.view.shape, self.there.mine.shape), ((0, 0), (0, 0)), "deren Kamera ist aus")
        self.there.camera(True)
        self.until(lambda: self.there.now.camera and self.here.now.theirs)
        self.moves(self.here.view)
        for _ in range(2):          # off and on again within the same call
            self.here.camera(False)
            self.until(lambda: not self.here.now.camera and not self.there.now.theirs)
            self.until(lambda: self.here.mine.shape == (0, 0))
            self.assertIsNone(self.lines[0].pipe.get_by_name("dichte"), "die Kamera ist losgelassen")
            self.here.camera(True)
            self.until(lambda: self.here.now.camera and self.there.now.theirs)
            self.moves(self.there.view)
        self.hears(self.other[0], -50, "der Ton geht weiter")

        def smaller():
            """Packets get lost until less is sent: how much it was by then depends on how long all this took (53f106f7)."""
            if leitung.size_for(self.lines[0].rate)[0] > 480:
                self.lines[0]._way_is(0.3, False)
            return self.there.view.shape == (480, 270)
        self.until(smaller)
        self.here.hang_up()
        self.until(lambda: self.there.now is None or self.there.now.phase == "vorbei")
        self.until(lambda: self.here.mine.shape == self.there.view.shape == (0, 0))

    def test_the_way_is_measured(self):
        self.begin(video=True, back=True)
        self.talks()
        first = self.lines[0].rate
        self.until(lambda: self.lines[0].rate > first and self.other[0].rate > first)

    def test_how_much_is_sent(self):
        self.assertEqual([leitung.size_for(r) for r in (120_000, 700_000, 2_500_000)], [(320, 15), (640, 30), (1280, 30)])
        self.assertGreater(leitung.rate_after(700_000, 0, False), 700_000)
        self.assertEqual(leitung.rate_after(700_000, 0.05, False), 700_000)
        self.assertLess(leitung.rate_after(700_000, 0, True), 500_000)
        self.assertEqual(leitung.rate_after(130_000, 0.5, True), leitung.LEAST)
        self.assertEqual(leitung.rate_after(2_490_000, 0, False), leitung.MOST)

    def test_somebody_who_knows_no_pictures(self):
        """1.0.68 and older: it rings as a voice call, and the line for pictures stays closed."""
        for old in (1, 0):
            with self.subTest(old):
                self.air.lines_know = lambda who: who != old
                self.air.sides[old][1].pictures = False
                self.begin(video=True)
                self.talks()
                self.assertFalse(self.here.now.can or self.there.now.can or self.here.now.camera)
                self.assertEqual((self.here.now.said, self.there.now.said), (telefon.SOUND_ONLY if old == 1 else "", ""), "gesagt wird es dem, der ein Bild wollte und könnte")
                self.there.camera(True)
                self.here.camera(True)
                time.sleep(1)
                self.assertFalse(self.here.now.camera or self.there.now.camera)
                self.hears(self.lines[-1], -50)
                self.here.hang_up()
                self.until(lambda: not self.here.busy and not self.there.busy)
                self.air.sides[old][1].pictures = True
                self.air.log.clear()
                self.lines.clear()
                self.other.clear()

    def test_the_answer_of_an_old_one(self):
        """4b0b7843: 1.0.68 gets my description without the line for pictures and answers one line short – completed, the real line has to take it."""
        cut = {}

        def bend(sdp):
            short, cut["line"] = anrufe.apart(sdp)
            self.assertTrue(cut["line"].startswith("m=video ") and "m=video" not in short)
            return short
        self.air.bend, self.air.lines_know, real = bend, lambda who: who != 1, self.max.phone_accept

        def accept(call, sdp, picture=None):
            self.assertNotIn("m=video", sdp)
            whole = anrufe.completed(sdp, cut["line"])
            self.assertTrue(anrufe.good_sdp(whole))
            return real(call, whole, None)
        self.max.phone_accept = accept
        self.begin(video=True)
        self.talks()
        self.assertFalse(self.here.now.camera or self.here.now.can)
        self.until(lambda: self.loud(self.lines[0]) > -50 and self.loud(self.other[0]) > -50)

    def test_a_locked_screen(self):
        """1ce3a760: nobody sits before it, so my camera is off and they know; the sound goes on. Unlocked: as before."""
        self.begin(video=True)
        self.talks()
        self.until(lambda: self.here.now.camera and self.there.now.theirs)
        self.here.lock(True)
        self.until(lambda: not self.here.now.camera and not self.there.now.theirs)
        self.until(lambda: self.here.mine.shape == self.there.view.shape == (0, 0))
        self.assertIsNone(self.lines[0].pipe.get_by_name("dichte"), "die Kamera ist losgelassen")
        self.hears(self.other[0], -50, "der Ton geht weiter")
        self.here.lock(False)
        self.until(lambda: self.here.now.camera and self.there.now.theirs)
        self.moves(self.there.view)
        self.here.camera(False)
        self.until(lambda: not self.here.now.camera)
        for on in (True, False):
            self.here.lock(on)
        time.sleep(1)
        self.assertFalse(self.here.now.camera or self.there.now.theirs, "war sie aus, bleibt sie aus")

    def test_locked_while_it_is_put_through(self):
        """Locked right after the click, before there is a line: the camera never goes on, not for a moment – and it does when I am back."""
        seen, show = [], self.here.show
        self.here.show = lambda call: (seen.append(bool(call and call.camera)), show(call))
        self.here.call(self.erika, "c", True)
        self.here.lock(True)
        self.until(lambda: self.there.now and self.there.now.phase == "klingelt")
        self.there.accept()
        self.talks()
        time.sleep(1)
        self.assertFalse(any(seen) or self.here.now.camera or self.there.now.theirs)
        self.assertEqual(self.here.mine.shape, (0, 0))
        self.here.lock(False)
        self.until(lambda: self.here.now.camera and self.there.now.theirs)
        self.moves(self.there.view)

    def test_locked_before_the_call_and_not_carried_into_the_next(self):
        self.there.lock(True)
        self.here.call(self.erika, "c", True)
        self.until(lambda: self.there.now and self.there.now.phase == "klingelt")
        self.there.accept(video=True)
        self.talks()
        self.until(lambda: self.there.now.theirs and not self.here.now.theirs)
        self.assertFalse(self.there.now.camera)
        self.here.hang_up()
        self.until(lambda: self.there.now is None)
        self.there.lock(False)
        time.sleep(0.5)
        self.assertTrue(self.there.now is None and self.there.mine.shape == (0, 0), "nach dem Anruf geht nichts mehr an")

    def test_a_camera_that_fails(self):
        from lichat import anrufbild
        self.begin()
        self.talks()
        good, anrufbild.CAMERA = anrufbild.CAMERA, "videotestsrc is-live=true num-buffers=20 ! identity error-after=10"
        self.addCleanup(setattr, anrufbild, "CAMERA", good)
        self.here.camera(True)
        self.until(lambda: self.here.now.said == telefon.DARK)
        self.until(lambda: not self.there.now.theirs)
        self.assertFalse(self.here.now.camera)
        self.assertEqual(self.here.now.phase, "spricht", "das Gespräch läuft weiter")
        anrufbild.CAMERA = good
        self.here.camera(True)
        self.until(lambda: self.there.now.theirs)
        self.moves(self.there.view)

    def test_somebody_elses_key(self):
        """webrtcbin itself would call this „connected“."""
        self.air.bend = lambda sdp: re.sub(r"(a=fingerprint:sha-256 )(.)", lambda m: m[1] + ("0" if m[2] != "0" else "1"), sdp)
        self.begin()
        self.until(lambda: self.there.now and self.there.now.phase == "vorbei")
        self.assertEqual(self.there.now.since, 0)
        line = self.other[0]
        self.assertTrue(not line.fine and line.told == leitung.FAILED)
        self.until(lambda: self.here.now is None or self.here.now.phase == "vorbei")

    def test_declined_and_missed(self):
        self.here.call(self.erika, "c")
        self.until(lambda: self.there.now and self.there.now.phase == "klingelt")
        self.hears(self.lines[0], -40, "es tutet")
        self.there.decline()
        self.until(lambda: self.here.now.said == "Abgelehnt")
        self.assertTrue(self.here.now.offer and not self.here.busy and self.there.now is None)

    def test_over_before_it_rang(self):
        """Calling and hanging up arrive in one go: no ringing, but it is said that somebody called."""
        said = []
        self.there.missed = lambda *what: said.append(what)
        self.max.phone_now = lambda: None
        self.max.lost = "bild"
        for what in ("klingelt", "ende"):
            self.there.heard(self.max, {"id": "1" * 16, "chat": "c", "phone": what})
        self.until(lambda: said)
        self.assertEqual(said, [("c", "Erika", True)])
        self.assertIsNone(self.there.now)


if __name__ == "__main__":
    unittest.main()
