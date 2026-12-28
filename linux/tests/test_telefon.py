"""Two computers call each other through the real line (1ce3a760): test tones instead of microphones, only on this computer."""

import os
import re
import sys
import threading
import time
import unittest
from pathlib import Path

os.environ.setdefault("LICHAT_MIKROFON", "audiotestsrc is-live=true wave=sine freq=440 volume=0.5")
os.environ.setdefault("LICHAT_LAUTSPRECHER", "level name=pegel interval=50000000 ! fakesink sync=true")
sys.path.insert(0, str(Path(__file__).parent))

import gi  # noqa: E402

gi.require_version("Gst", "1.0")
from gi.repository import GLib, Gst  # noqa: E402

from lichat import leitung, telefon  # noqa: E402

WHY = leitung.possible()


class Air:
    """The two of them without a server: what one sends is there for the other at once."""

    def __init__(self):
        self.sides, self.log, self.ways = [], [], []

    def person(self, name):
        air, me = self, len(self.sides)

        class Account:
            def __init__(self):
                self.offer, self.ended, self.chats = None, [], {}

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

            def phone_call(self, _cid, sdp, relay=None):
                self.tell(phone="klingelt", sdp=air.bend(sdp))
                return "1" * 16

            def phone_now(self):
                return {"id": "1" * 16, "chat": "c", "with": self.phone_partner(""), "rest": 45}

            def phone_offer(self, _id):
                return self.offer

            def phone_accept(self, _id, sdp):
                return self.tell(phone="an", sdp=sdp)

            def phone_decline(self, _id):
                return self.tell(phone="ab")

            def phone_ways(self, _id, ways):
                air.ways.append(ways)
                return self.tell(phone="weg", wege=ways)

            def phone_connected(self, _id):
                pass

            def phone_end(self, _id, failed=False):
                self.ended.append(failed)
                return self.tell(phone="ende")
        account, lines = Account(), []

        def line(way, state):
            lines.append(leitung.Line(way, state))
            return lines[-1]
        phone = telefon.Telefon(lambda _call: None, line=line)
        self.sides.append((account, phone))
        return account, phone, lines

    bend = staticmethod(lambda sdp: sdp)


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

    def until(self, what, seconds=15):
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
        self.until(lambda: len(got) >= 12, 5)
        line.pipe.get_bus().set_sync_handler(line._bus)
        return max(got[-6:])

    def begin(self):
        self.here.call(self.erika, "c")
        self.until(lambda: self.there.now and self.there.now.phase == "klingelt")
        self.assertEqual(self.other, [], "kein Mikrofon, bevor angenommen ist")
        self.assertNotIn((0, "weg"), self.air.log)
        self.there.accept()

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
        self.assertGreater(self.loud(self.lines[0]), -50)
        self.assertGreater(self.loud(self.other[0]), -50)
        self.here.mute(True)
        time.sleep(1)
        self.assertLess(self.loud(self.other[0]), -60, "stumm heißt still")
        self.here.mute(False)
        self.here.hang_up()
        self.until(lambda: self.there.now is None or self.there.now.phase == "vorbei")
        self.assertEqual((self.erika.ended, self.max.ended), ([False], []))
        self.assertTrue(self.lines[0].closed and self.other[0].closed)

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
        self.assertGreater(self.loud(self.lines[0]), -40, "es tutet")
        self.there.decline()
        self.until(lambda: self.here.now.said == "Abgelehnt")
        self.assertTrue(self.here.now.offer and not self.here.busy and self.there.now is None)


if __name__ == "__main__":
    unittest.main()
