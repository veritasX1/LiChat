"""Card 9dc45951: messages by Bluetooth. The air is a pair of carriers, the packets are real ones out of the core; BlueZ is
played by a little bus. Invented people."""
import tempfile
import time
import types
import unittest
import uuid
from pathlib import Path

from gi.repository import GLib

from funkgeraet import Radio
import nie_echt  # noqa: E402,F401  never the real camera or microphone
from test_account import Base

from lichat import bluetooth, funk, licht, lichat_core, mesh, rundruf
from lichat.account import CALLS, LiChatError
from lichat.account import LiChatError


class Air:
    def __init__(self):
        self.sides, self.lose, self.sent = [], lambda n: False, []

    def side(self):
        self.sides.append(Side(self))
        return self.sides[-1]

    def meet(self):
        """The newest epoch both know – as in the radio."""
        a, b = (dict(map(reversed, ((e, bytes(i)) for e, i in s.core.treffpunkt(5)))) for s in self.sides)
        epoch = max((a[i] for i in a.keys() & b.keys()), default=None)
        for s in self.sides:
            s.linked(epoch)
        return epoch


class Side(funk.Carrier):
    def __init__(self, air):
        self.air, self.core = air, None

    def start(self, core, linked, got, over):
        self.core, self.linked, self.got, self.over = core, linked, got, over

    def send(self, packet):
        n = len(self.air.sent)
        self.air.sent.append(packet)
        if not self.air.lose(n):
            for other in self.air.sides:
                if other is not self and other.core:
                    GLib.idle_add(lambda other=other: other.got(packet) if other.core else None)

    def again(self):
        self.linked(None)

    def stop(self):
        self.core = None


class Funk(Base):
    def setUp(self):
        super().setUp()
        self.times = funk.WAIT_MS, funk.PART_MS
        funk.WAIT_MS, funk.PART_MS = 40, 20
        self.air = Air()

    def tearDown(self):
        funk.WAIT_MS, funk.PART_MS = self.times
        super().tearDown()

    def pair(self):
        max_, erika = self.person("max"), self.person("erika")
        cid = max_.start(["erika"])
        for _ in range(2):
            erika.fetch(), max_.fetch()
        return cid, max_, erika

    def talk(self, account, cid):
        said, news = [], []
        talk = funk.Talk(account, cid, lambda t, busy: said.append(t), news.extend, said.append, lambda job: job(), self.air.side())
        talk.said, talk.got = said, news
        talk.open()
        self.addCleanup(talk.close)
        return talk

    def spin(self, until, ms=20000):
        late = []
        timer = GLib.timeout_add(ms, lambda: late.append(1) and False)
        while not until() and not late:
            GLib.MainContext.default().iteration(True)
        self.assertFalse(late, "zu lange gewartet")
        GLib.source_remove(timer)

    def texts(self, account, cid):
        return [m["text"] for m in account.chats[cid]["messages"] if m.get("text")]

    def test_both_ways_and_lost_packets(self):
        cid, max_, erika = self.pair()
        a, b = self.talk(max_, cid), self.talk(erika, cid)
        with self.assertRaises(LiChatError):
            a.send("Noch niemand da")
        self.assertIsNotNone(self.air.meet())
        long = "Grüße, 🙂 bis später! " * 12
        self.air.lose = lambda n: n in (1, 4)
        a.send(long)
        self.spin(lambda: a.said[-1] == "Angekommen.")
        self.assertEqual(self.texts(erika, cid), [long.strip()])
        b.send("Danke")
        self.spin(lambda: b.said[-1] == "Angekommen.")
        self.assertIn("Danke", self.texts(max_, cid))
        self.assertTrue(all(len(p) <= 140 for p in self.air.sent))
        for account in (max_, erika):                     # the network brings the same messages: once each
            account.fetch()
            self.assertEqual(len(self.texts(account, cid)), 2)
        self.assertTrue(all(m.get("funk") and not m.get("ton") for m in erika.chats[cid]["messages"] if m.get("text")))

    def test_link_lost_goes_over_the_network(self):
        cid, max_, erika = self.pair()
        a = self.talk(max_, cid)
        self.talk(erika, cid)
        self.air.meet()
        self.air.lose = lambda n: True
        a.send("Hallo")
        a.carrier.linked(None)
        self.assertFalse(a.sending)
        erika.fetch()
        self.assertEqual(self.texts(erika, cid), ["Hallo"])

    def test_nobody_answers(self):
        cid, max_, erika = self.pair()
        a = self.talk(max_, cid)
        self.talk(erika, cid)
        self.air.meet()
        self.air.lose = lambda n: True
        a.send("Hallo")
        self.spin(lambda: not a.sending)
        self.assertIn("Keine Bestätigung", a.said[-1])
        self.assertIn("Sucht neu", a.said[-1])            # not into nowhere for ever
        self.air.lose = lambda n: False
        self.air.meet()
        a.send("Noch einmal")
        self.spin(lambda: a.said[-1] == "Angekommen.")

    def test_strangers_and_old_packets_change_nothing(self):
        cid, max_, erika = self.pair()
        a, b = self.talk(max_, cid), self.talk(erika, cid)
        self.air.meet()
        a.send("Hallo")
        self.spin(lambda: a.said[-1] == "Angekommen.")
        packet = self.air.sent[0]
        b.close()
        c = self.talk(erika, cid)
        c.carrier.got(packet)
        c.carrier.got(b"Unfug")
        c.carrier.got(b"")
        self.assertEqual(self.texts(erika, cid), ["Hallo"])

    def test_the_ids_change_and_allow_wrong_clocks(self):
        cid, max_, erika = self.pair()
        a, b = max_.sound_open(cid, "funk"), erika.sound_open(cid, "funk")
        now = 1_800_000_000
        self.assertFalse(set(bluetooth.meetings(a, now)) & set(bluetooth.meetings(a, now + 3 * bluetooth.SLOT_S)))
        announced = {str(uuid.UUID(bytes=bytes(i))) for _e, i in b.treffpunkt(bluetooth.slot(now + 800))}
        self.assertTrue(announced <= set(bluetooth.meetings(a, now)))


class Sight:
    """Two devices whose cameras see the other's light, as pictures of 64 × 48 dots, 30 a second."""

    def __init__(self):
        self.devices, self.blinks, self.dazzled = [], 0, lambda n: False

    def device(self):
        self.devices.append(Lamp(self))
        return self.devices[-1]


class Lamp:
    def __init__(self, sight):
        self.sight, self.seen = sight, None

    def look(self, _morse, seen, _failed):
        self.seen = seen

    def dark(self):
        pass

    def stop(self):
        self.seen = None

    def blink(self, times, done):
        from lichat import lichat_core
        self.seen, sight = None, self.sight
        n, sight.blinks = sight.blinks, sight.blinks + 1
        other = next(d for d in sight.devices if d is not self)

        def over():
            done(None)
            edges, at = [], 1000
            for t in times:
                edges.append((at, at + t))
                at += t
            eye = lichat_core.Auge(False)
            for now in range(0, 0 if sight.dazzled(n) else at + 2000, 33):
                luma = bytearray(b"\x3c" * 64 * 48)
                if any(a <= now < b for a, b in edges[::2]):
                    luma[64 * 20 + 30:64 * 20 + 35] = b"\xdc" * 5
                for event in eye.bild(now, bytes(luma), 64, 64, 48):
                    if other.seen:
                        other.seen(event)
            return False
        GLib.idle_add(over)


class Light(Funk):
    test_both_ways_and_lost_packets = test_link_lost_goes_over_the_network = test_nobody_answers = None
    test_strangers_and_old_packets_change_nothing = test_the_ids_change_and_allow_wrong_clocks = None

    def setUp(self):
        super().setUp()
        self.pauses, licht.PAUSE_MS = licht.PAUSE_MS, 5
        self.addCleanup(lambda: setattr(licht, "PAUSE_MS", self.pauses))
        self.sight = Sight()

    def shine(self, account, cid):
        said = []
        carrier = licht.Licht(self.sight.device(), said.append, lambda on: None)
        carrier.patience = lambda _p: 900
        talk = funk.Talk(account, cid, lambda t, busy: said.append(t), lambda _n: None, said.append, lambda job: job(), carrier)
        talk.said = said
        talk.open()
        self.addCleanup(talk.close)
        return talk

    def test_there_and_back(self):
        cid, max_, erika = self.pair()
        a, b = self.shine(max_, cid), self.shine(erika, cid)
        self.sight.dazzled = lambda n: n == 1                 # the first answer gets lost
        a.send("Grüße 🙂")
        self.spin(lambda: "Angekommen." in a.said, 8000)
        self.assertEqual(self.sight.blinks, 4)
        b.send("Um acht")
        self.spin(lambda: "Angekommen." in b.said, 8000)
        self.assertEqual(self.texts(max_, cid), ["Grüße 🙂", "Um acht"])
        for account in (max_, erika):
            account.fetch()
            self.assertEqual(self.texts(account, cid), ["Grüße 🙂", "Um acht"])
            self.assertTrue(all(m.get("licht") for m in account.chats[cid]["messages"] if m.get("text")))

    def test_nobody_answers_or_abort(self):
        cid, max_, erika = self.pair()
        a = self.shine(max_, cid)
        self.shine(erika, cid)
        self.sight.dazzled = lambda n: True
        a.send("Hallo")
        self.spin(lambda: any(t == funk.NO_ANSWER for t in a.said), 8000)
        self.assertEqual(self.sight.blinks, 2)
        a.send("Zweite")
        a.carrier.abort()
        a.abort()
        self.assertTrue(a.said[-1].startswith("Abgebrochen"))
        erika.fetch()
        self.assertEqual(self.texts(erika, cid), ["Hallo", "Zweite"])

    def test_the_screen_stays_dark_after_the_last_flash(self):
        """26.12.: the bright desktop was back right behind it, and for a phone the last flash never ended. The camera looks meanwhile."""
        seen = []
        device = licht.Rechner(None, lambda on: seen.append((time.monotonic(), on)))
        loop, done = GLib.MainContext.default(), []
        device.blink([100, 240, 100], lambda error: (done.append(time.monotonic()), device._halt()))
        until = time.monotonic() + 6
        while time.monotonic() < until and not (done and seen[-1][1] is None):
            loop.iteration(False)
            time.sleep(0.002)
        self.assertEqual([on for _, on in seen[-3:]], [True, False, None])
        self.assertGreater(seen[-1][0] - seen[-2][0], 1.2)
        self.assertGreater(done[0] - seen[-2][0], 0.09)          # the camera opens when the darkness is drawn, not before
        # „Abbrechen“ closes it at once
        device.blink([100, 240, 100], done.append)
        device.dark()
        self.assertIsNone(seen[-1][1])

    def test_screen_never_more_than_three_a_second(self):
        lit, done = [], []
        device = licht.Rechner(None, lambda on: lit.append(time.monotonic()) if on else None)
        device.blink([100, 60] * 8, done.append)              # asked for too fast
        self.spin(lambda: done, 6000)
        self.assertEqual((len(lit), done), (8, [None]))
        self.assertTrue(all(c - a >= 0.99 for a, c in zip(lit, lit[3:])))

    def test_camera_reads_morse(self):
        """The real pipeline with a film: 64 × 48 dots, 30 pictures a second, a lamp that says SOS; and no camera at all."""
        from lichat import lichat_core
        seen, failed, pictures, at, edges = [], [], [], 700, []
        for t in lichat_core.morse("SOS"):
            edges.append((at, at + t))
            at += t
        film = Path(self.enterContext(tempfile.TemporaryDirectory())) / "film"
        with open(film, "wb") as out:
            for n in range((at + 1500) * 30 // 1000):
                luma = bytearray(b"\x3c" * 64 * 48)
                if any(a <= n * 1000 / 30 < b for a, b in edges[::2]):
                    for y in range(18, 23):
                        luma[64 * y + 30:64 * y + 35] = b"\xdc" * 5
                out.write(luma)
        device = licht.Rechner(pictures.append, lambda on: None,
                               f"filesrc location={film} ! rawvideoparse width=64 height=48 format=gray8 framerate=30/1 ! clocksync")
        device.look(True, seen.append, failed.append)
        self.spin(lambda: "".join(e[1] for e in seen if e[0] == "text").strip() == "SOS" or failed, 12000)
        self.assertFalse(failed)
        device.stop()
        self.assertTrue(pictures)
        device = licht.Rechner(pictures.append, lambda on: None, "v4l2src device=/dev/video99")
        device.look(True, seen.append, failed.append)
        self.spin(lambda: failed)
        self.assertIn("Keine Kamera", failed[0])
        self.assertIsNone(device.pipeline)



class MorseTone(unittest.TestCase):
    def test_from_one_to_the_other(self):
        """The real pipelines with a file instead of loudspeaker and microphone."""
        from lichat import lichat_core, ton
        with tempfile.TemporaryDirectory() as folder:
            raw = Path(folder) / "klang"
            raw.write_bytes(ton.QUIET * 4 + lichat_core.morse_klang(lichat_core.morse_zeiten("Komme gleich")) + ton.QUIET * 12)
            old, ton.SOURCE = ton.SOURCE, f"filesrc location={raw} ! rawaudioparse format=pcm pcm-format=s16le sample-rate=48000 num-channels=1"
            self.addCleanup(setattr, ton, "SOURCE", old)
            seen, failed = [], []
            device = ton.MorseTon()
            device.look(True, seen.append, failed.append)
            loop, until = GLib.MainContext.default(), time.monotonic() + 15
            while time.monotonic() < until and ("licht", False) not in seen:
                loop.iteration(False)
                time.sleep(0.002)
            device.stop()
        self.assertEqual("".join(e[1] for e in seen if e[0] == "text").strip(), "KOMME GLEICH")
        self.assertEqual((seen[0], failed), (("licht", True), []))



class Meshtastic(Base):
    """321eebee: through two radios that hear each other."""
    pair, spin, texts = Funk.pair, Funk.spin, Funk.texts

    def radio_talk(self, account, cid, radio):
        said, news = [], []
        talk = funk.Talk(account, cid, lambda t, busy: said.append(t), news.extend, said.append, lambda job: job(), mesh.Mesh(radio.where, said.append))
        talk.said, talk.got = said, news
        talk.open()
        self.addCleanup(talk.close)
        return talk

    def test_there_and_back_and_nobody(self):
        cid, max_, erika = self.pair()
        air = []
        radios = [Radio(air), Radio(air)]
        for radio in radios:
            self.addCleanup(radio.close)
        a, b = self.radio_talk(max_, cid, radios[0]), self.radio_talk(erika, cid, radios[1])
        self.spin(lambda: a.epoch is not None and b.epoch is not None)
        for one, other, text in ((a, erika, "Hallo"), (b, max_, "Lang " * 40)):
            one.send(text)
            self.spin(lambda: one.said[-1] == "Angekommen.")
            self.assertEqual(self.texts(other, cid)[-1], text.strip())
            self.assertTrue(other.chats[cid]["messages"][-1]["mesh"])
        b.close()
        self.addCleanup(GLib.source_remove, GLib.timeout_add(50, lambda: True))          # spin looks again
        self.spin(lambda: radios[1].client is None)
        a.send("Hört mich wer?")
        self.spin(lambda: "Kein anderes Funkgerät hat es gehört." in a.said)
        radios[0].close()
        self.spin(lambda: "Die Verbindung zum Funkgerät ist weg" in a.said)

    def test_no_region_no_radio(self):
        cid, max_, _ = self.pair()
        radio = Radio([], region=0)
        self.addCleanup(radio.close)
        talk = self.radio_talk(max_, cid, radio)
        self.spin(lambda: mesh.NO_REGION in talk.said)
        radio.close()
        time.sleep(0.05)
        talk = self.radio_talk(max_, cid, radio)
        self.spin(lambda: "Das Funkgerät ist nicht erreichbar" in talk.said)


class FakeBus:
    """As much of BlueZ as bluetooth.py talks to: one phone that announces [service]."""
    PHONE = "/org/bluez/hci0/dev_1"

    def __init__(self, service, powered=True):
        self.service, self.calls, self.signals, self.powered, self.wrote = service, [], {}, powered, []

    def signal_subscribe(self, _s, _i, member, _p, _a, _f, what):
        self.signals[member] = what
        return member

    def signal_unsubscribe(self, member):
        self.signals.pop(member)

    def emit(self, member, path, args):
        if member in self.signals:
            self.signals[member](self, None, path, None, member, args)

    def changed(self, path, interface, **values):
        self.emit("PropertiesChanged", path, GLib.Variant("(sa{sv}as)", (interface, values, [])))

    def call(self, _bus, path, interface, method, args, _t, _f, _ms, _c, done):
        self.calls.append(method)

        def answer():
            result = GLib.Variant("()", ())
            if method == "GetManagedObjects":
                result = GLib.Variant("(a{oa{sa{sv}}})", ({"/org/bluez/hci0": {bluetooth.ADAPTER: {"Powered": GLib.Variant("b", self.powered)}}},))
            done(self, result)
            if method == "StartDiscovery":
                for i, ids in enumerate((["0000180a-0000-1000-8000-00805f9b34fb"], [self.service])):
                    self.emit("InterfacesAdded", f"/org/bluez/hci0/dev_{i}", GLib.Variant("(oa{sa{sv}})", (f"/org/bluez/hci0/dev_{i}", {
                        bluetooth.DEVICE: {"RSSI": GLib.Variant("n", -50), "UUIDs": GLib.Variant("as", ids)}})))
            elif method == "Connect":
                char = path + "/service1/char1"
                self.emit("InterfacesAdded", char, GLib.Variant("(oa{sa{sv}})", (char, {
                    bluetooth.CHAR: {"UUID": GLib.Variant("s", bluetooth.characteristic(self.service))}})))
                self.changed(path, bluetooth.DEVICE, ServicesResolved=GLib.Variant("b", True))
            elif method == "WriteValue":
                self.wrote.append(bytes(args.unpack()[0]))
            return False
        GLib.idle_add(answer)

    def call_finish(self, result):
        return result


class StrictBus(FakeBus):
    """Like the real one: one thing at a time, and no second search on top of a running one (InProgress)."""
    def __init__(self, service="x", slow=30, refuse=0):
        super().__init__(service)
        self.slow, self.refuse, self.running, self.pending, self.most = slow, refuse, False, False, 0

    def call(self, *args):
        method, done = args[3], args[-1]
        if method not in ("StartDiscovery", "StopDiscovery"):
            return super().call(*args)
        self.calls.append(method)
        bad = self.pending or self.running == (method == "StartDiscovery")
        if method == "StartDiscovery" and self.refuse:
            self.refuse, bad = self.refuse - 1, True
        if bad:
            GLib.idle_add(lambda: done(self, GLib.Error("InProgress")) and False)
            return
        self.pending = True

        def answer():
            self.pending, self.running = False, method == "StartDiscovery"
            done(self, None)
            return False
        GLib.timeout_add(self.slow, answer)

    def call_finish(self, result):
        if isinstance(result, GLib.Error):
            raise result
        return result if result is not None else GLib.Variant("()", ())


class Looking(Funk):
    """The search goes on for as long as it is open (Michelle 26.12.: it ended after a minute)."""
    test_both_ways_and_lost_packets = test_link_lost_goes_over_the_network = test_nobody_answers = None
    test_strangers_and_old_packets_change_nothing = test_the_ids_change_and_allow_wrong_clocks = None

    def setUp(self):
        super().setUp()
        old, bluetooth.Search.AGAIN_MS = bluetooth.Search.AGAIN_MS, 50
        self.addCleanup(setattr, bluetooth.Search, "AGAIN_MS", old)

    def open(self, bus):
        ends = []
        carrier = rundruf.Funk(bus)
        carrier.start(lichat_core.Rundruf(False), lambda _e: None, ends.append, lambda _t: None)
        self.addCleanup(lambda: carrier.stop() if bus.signals else None)
        return carrier, ends

    def test_every_minute_anew(self):
        bus = StrictBus()
        carrier, ends = self.open(bus)
        self.spin(lambda: bus.running)
        for n in range(2, 5):
            carrier._minute()
            self.spin(lambda: bus.calls.count("StartDiscovery") == n and bus.running)
        self.assertEqual((ends, bus.calls.count("StopDiscovery")), ([], 3))

    def test_a_refusal_is_not_the_end(self):
        bus = StrictBus(refuse=3)
        _carrier, ends = self.open(bus)
        self.spin(lambda: bus.running)
        self.assertEqual(ends, [])

    def test_it_gives_up_in_the_end(self):
        bus = StrictBus(refuse=99)
        _carrier, ends = self.open(bus)
        self.spin(lambda: ends)
        self.assertEqual(ends, ["Bluetooth kann gerade nicht suchen. Versuch es noch einmal."])
        self.assertFalse(bus.signals)

    def test_closed_while_it_begins_and_opened_again(self):
        """Nothing goes on looking, whenever it was closed – and the next one gets its turn."""
        bus = StrictBus()
        first, _ = self.open(bus)
        self.spin(lambda: bus.pending)
        first.stop()
        self.assertTrue(bus.pending, "BlueZ ist noch dabei")
        second, ends = self.open(bus)
        self.spin(lambda: bus.running and not bus.pending and second.search.on and not second.search.busy)
        second.stop()
        self.spin(lambda: not bus.running and not bus.pending)
        self.assertEqual(ends, [])


class BlueZ(Funk):
    test_both_ways_and_lost_packets = test_link_lost_goes_over_the_network = test_nobody_answers = None
    test_strangers_and_old_packets_change_nothing = test_the_ids_change_and_allow_wrong_clocks = None

    def carrier(self, core, bus):
        said = {"epochen": [], "pakete": [], "ende": []}
        carrier = bluetooth.Bluetooth(bus)
        carrier.start(core, said["epochen"].append, said["pakete"].append, said["ende"].append)
        self.addCleanup(lambda: carrier.stop() if bus.signals else None)
        return carrier, said

    def test_finds_only_the_right_phone_and_talks(self):
        cid, max_, erika = self.pair()
        core = max_.sound_open(cid, "funk")
        epoch, meeting = erika.sound_open(cid, "funk").treffpunkt(bluetooth.slot())[0]
        bus = FakeBus(str(uuid.UUID(bytes=bytes(meeting))))
        carrier, said = self.carrier(core, bus)
        self.spin(lambda: said["epochen"])
        self.assertEqual(said["epochen"], [epoch])
        self.assertEqual(carrier.device, bus.PHONE)
        for p in (b"eins", b"zwei", b"drei"):
            carrier.send(p)
        self.spin(lambda: len(bus.wrote) == 3)
        self.assertEqual(bus.wrote, [b"eins", b"zwei", b"drei"])
        bus.changed(carrier.char, bluetooth.CHAR, Value=GLib.Variant("ay", b"Antwort"))
        self.assertEqual(said["pakete"], [b"Antwort"])
        bus.changed(bus.PHONE, bluetooth.DEVICE, Connected=GLib.Variant("b", False))
        self.assertIsNone(said["epochen"][-1])
        self.spin(lambda: len(said["epochen"]) == 3)          # looks again, finds it again
        carrier.stop()
        self.spin(lambda: bus.calls.count("RemoveDevice") == 2)
        self.assertFalse(bus.signals)
        self.assertNotIn("Pair", bus.calls)

    def test_a_phone_that_is_paired_stays_paired(self):
        """RemoveDevice would take the person's own pairing with it."""
        cid, max_, erika = self.pair()
        core = max_.sound_open(cid, "funk")
        for mark in ("Paired", "Trusted"):
            bus = FakeBus(str(uuid.UUID(bytes=bytes(erika.sound_open(cid, "funk").treffpunkt(bluetooth.slot())[0][1]))))
            carrier, said = self.carrier(core, bus)
            self.spin(lambda: said["epochen"])
            bus.changed(bus.PHONE, bluetooth.DEVICE, **{mark: GLib.Variant("b", True)})
            carrier.stop()
            self.spin(lambda: "Disconnect" in bus.calls)
            self.assertNotIn("RemoveDevice", bus.calls)
            self.assertNotIn("Pair", bus.calls)

    def test_the_phone_ends_it_and_the_link_stays_up(self):
        cid, max_, erika = self.pair()
        bus = FakeBus(str(uuid.UUID(bytes=bytes(erika.sound_open(cid, "funk").treffpunkt(bluetooth.slot())[0][1]))))
        carrier, said = self.carrier(max_.sound_open(cid, "funk"), bus)
        self.spin(lambda: said["epochen"])
        bus.emit("InterfacesRemoved", "/", GLib.Variant("(oas)", (carrier.char, [bluetooth.CHAR])))
        self.assertIsNone(said["epochen"][-1])
        self.spin(lambda: len(said["epochen"]) == 3)
        carrier.again()                                       # nobody answers
        self.assertIsNone(said["epochen"][-1])
        self.spin(lambda: len(said["epochen"]) == 5)

    def test_switched_off_is_said_and_not_switched_on(self):
        cid, max_, _erika = self.pair()
        bus = FakeBus("x", powered=False)
        _carrier, said = self.carrier(max_.sound_open(cid, "funk"), bus)
        self.spin(lambda: said["ende"])
        self.assertEqual(said["ende"], [bluetooth.OFF])
        self.assertEqual(bus.calls, ["GetManagedObjects"])


class Hall:
    """A room for tones: what one plays, the others hear. As the player and the ear of rundruf.Toene."""
    def __init__(self):
        self.sides = []

    def side(self):
        side = HallSide(self)
        self.sides.append(side)
        return side


class HallSide:
    def __init__(self, hall):
        self.hall, self.ear, self.deaf = hall, None, False

    def start(self, heard, _over, _level, seconds=None, ear=None):
        self.heard, self.ear = heard, ear

    def play(self, pcm, done):
        for side in self.hall.sides:
            if side.ear and not side.deaf:
                sound = bytes(pcm) + bytes(96000)
                for i in range(0, len(sound), 9600):
                    found = side.ear.hoeren(sound[i:i + 9600])
                    if found:
                        side.heard(found)
        GLib.idle_add(lambda: done(None) and False)

    def stop(self):
        self.ear = None


class CallBus(FakeBus):
    """Phones around: [calls] {path: packet} announce a call, [open_] listen. One of them can be slow or strange."""
    def __init__(self, calls=(), open_=()):
        super().__init__("x")
        self.around = {**{p: (rundruf.CALL + f"0000{int.from_bytes(d[1:5], 'big'):08x}", d) for p, d in dict(calls).items()}, **{p: (rundruf.OPEN_ID, None) for p in open_}}
        self.mute, self.got = set(), []

    def announce(self, path):
        self.emit("InterfacesAdded", path, GLib.Variant("(oa{sa{sv}})", (path, {bluetooth.DEVICE: {
            "RSSI": GLib.Variant("n", -50), "UUIDs": GLib.Variant("as", [self.around[path][0]])}})))

    def call(self, _bus, path, interface, method, args, _t, _f, _ms, _c, done):
        self.calls.append((method, path))
        if path in self.mute and method == "Connect":
            return

        def answer():
            result = GLib.Variant("()", ())
            if method == "GetManagedObjects":
                result = GLib.Variant("(a{oa{sa{sv}}})", ({"/org/bluez/hci0": {bluetooth.ADAPTER: {"Powered": GLib.Variant("b", True)}}},))
            elif method == "ReadValue":
                result = GLib.Variant("(ay)", (self.around[path.split("/service")[0]][1],))
            done(self, result)
            if method == "StartDiscovery":
                for p in self.around:
                    self.announce(p)
            elif method == "Connect":
                char = path + "/service1/char1"
                self.emit("InterfacesAdded", char, GLib.Variant("(oa{sa{sv}})", (char, {bluetooth.CHAR: {"UUID": GLib.Variant("s", bluetooth.characteristic(self.around[path][0]))}})))
                self.changed(path, bluetooth.DEVICE, ServicesResolved=GLib.Variant("b", True))
            elif method == "WriteValue":
                self.got.append((path.split("/service")[0], bytes(args.unpack()[0])))
            return False
        GLib.idle_add(answer)


class Rundruf(Base):
    """9794eef5: a call to everybody nearby."""
    spin, texts = Funk.spin, Funk.texts

    def ruf(self, account, *carriers):
        account.calls_open()
        said, missing = [], []
        ruf = rundruf.Ruf(account, carriers, said.append, lambda: None, lambda _on: None, said.append, missing.append)
        ruf.said, ruf.missing = said, missing
        ruf.open()
        self.addCleanup(ruf.close)
        return ruf

    def test_tones_reach_everybody_who_listens(self):
        """Nobody shares a conversation, and nothing goes to the server."""
        hall, people = Hall(), [self.person(n) for n in ("max", "erika", "moritz")]
        rufe = []
        for account in people:
            side = hall.side()
            rufe.append(self.ruf(account, rundruf.Toene(player=side, ear=side)))
        rufe[2].close()
        for account in people:
            account.server.call = lambda *a, **k: self.fail(f"Server gefragt: {a}")
        text = "Wer kommt mit? 🙂 Größe egal"
        self.assertTrue(rufe[0].send(text, ["ton"]))
        self.assertFalse(rufe[0].send("noch einer", ["ton"]), "erst der eine")
        self.spin(lambda: rufe[0].said[-1].startswith("Gerufen"))
        self.assertEqual([self.texts(a, CALLS) for a in people], [[text], [text], []])
        message = people[1].chats[CALLS]["messages"][0]
        self.assertEqual((message["from"], message["rundruf"], message["morse"]), ("", "ton", True))
        self.assertEqual(rufe[1].said[-1], "Rundruf empfangen.")

    def test_a_call_says_nothing_about_the_sender(self):
        account = self.person("max")
        packet = lichat_core.Rundruf(False).senden("Hallo", 1)
        for secret in (account.username.encode(), account.device_id.encode(), bytes.fromhex(account.device_id) if len(account.device_id) % 2 == 0 and all(c in "0123456789abcdef" for c in account.device_id) else b"max"):
            self.assertNotIn(secret, packet)
        self.assertEqual(len(packet), 1 + 4 + 5 + 3)

    def test_the_conversation_stays_here(self):
        max_, erika = self.person("max"), self.person("erika")
        cid = max_.calls_open()
        max_.call_note("Hallo", True, "ton")
        for what in (lambda: max_.send(cid, "Hallo"), lambda: max_.add(cid, ["erika"])):
            with self.assertRaises(LiChatError):
                what()
        max_.pin(cid, True), max_.mute(cid, True), max_.mark_read(cid), max_.mark_unread(cid)
        max_.fetch(), max_.resend_failed()
        self.assertEqual(max_.unread(cid), 1)
        self.assertFalse(max_.sound_possible(cid))
        self.assertEqual(max_.title(cid), "Rundruf")
        self.assertNotIn("erika", max_.members(cid))
        max_.delete_chat(cid)
        self.assertNotIn(cid, max_.filtered())
        max_.calls_open()
        self.assertEqual(self.texts(max_, cid), ["Hallo"])
        self.assertNotIn(cid, erika.chats)

    def test_bluetooth_reads_calls_once(self):
        maker = lichat_core.Rundruf(False)
        packets = [maker.senden(t, n) for n, t in ((7, "Eins"), (8, "Zwei"))]
        bus = CallBus({"/org/bluez/hci0/dev_a": packets[0], "/org/bluez/hci0/dev_b": packets[1]}, ["/org/bluez/hci0/dev_c"])
        account = self.person("max")
        ruf = self.ruf(account, rundruf.Funk(bus))
        self.spin(lambda: len(self.texts(account, CALLS)) == 2)
        self.spin(lambda: bus.calls.count(("StartDiscovery", "/org/bluez/hci0")) == 3)
        for path in bus.around:
            bus.announce(path)
        self.assertEqual(sorted(self.texts(account, CALLS)), ["Eins", "Zwei"])
        self.assertEqual(sum(m == "Connect" for m, _ in bus.calls), 2, "Bekanntes nicht noch einmal, Empfänger nur zum Rufen")
        self.assertEqual(sum(m == "RemoveDevice" for m, _ in bus.calls), 2)
        ruf.close()
        self.assertFalse(bus.signals)

    def test_bluetooth_calls_the_phones_that_listen(self):
        bus = CallBus({}, ["/org/bluez/hci0/dev_a", "/org/bluez/hci0/dev_b"])
        account = self.person("max")
        ruf = self.ruf(account, rundruf.Funk(bus, call_s=2.5))
        ruf.send("Hallo Handys", ["funk"])
        self.spin(lambda: ruf.said[-1].startswith("Gerufen"), 6000)
        self.assertEqual(ruf.said[-1], "Gerufen. In der Nähe haben es 2 Handys bekommen.")
        self.assertEqual([lichat_core.Rundruf(False).nehmen(p) for _, p in bus.got], [("ruf", "Hallo Handys")] * 2)
        bus.around.clear()
        radio = ruf.carriers[0]
        radio.objects = {k: v for k, v in radio.objects.items() if "dev_" not in k}
        radio.call_s = 0.1
        ruf.send("Noch jemand?", ["funk"])
        self.spin(lambda: ruf.said[-1] == "Kein Handy in der Nähe ist auf Empfang.")

    def test_a_strange_device_holds_nobody_up(self):
        packet = lichat_core.Rundruf(False).senden("Echt", 9)
        bus = CallBus({"/org/bluez/hci0/dev_a": lichat_core.Rundruf(False).senden("Hängt", 1), "/org/bluez/hci0/dev_b": packet[:-1] + b"x"})
        bus.around["/org/bluez/hci0/dev_c"] = (rundruf.CALL + "000000000009", packet)
        bus.mute.add("/org/bluez/hci0/dev_a")
        old, rundruf.LINK_MS = rundruf.LINK_MS, 100
        self.addCleanup(setattr, rundruf, "LINK_MS", old)
        account = self.person("max")
        self.ruf(account, rundruf.Funk(bus))
        self.spin(lambda: self.texts(account, CALLS) == ["Echt"])

    def test_a_late_answer_changes_nothing(self):
        """53f106f7: the connection that was given up answers after all, with yes or no, while the next phone is being read."""
        for word in ("yes", "no"):
            carrier, given = rundruf.Funk(CallBus()), []
            carrier._call = lambda _p, _i, method, _a=None, yes=None, no=None, *_r, given=given: given.append((method, yes, no))
            carrier.search, carrier.core = types.SimpleNamespace(wanted=True), lichat_core.Rundruf(False)
            carrier._look = lambda _on: None
            for path in ("/a", "/b"):
                carrier.objects[path] = {bluetooth.DEVICE: {"RSSI": -50, "UUIDs": [rundruf.CALL + "000000000001"]}}
                carrier._seen(path)
                self.assertEqual(carrier.device, path)
                if path == "/a":
                    carrier._lost()
            _method, yes, no = next(g for g in given if g[0] == "Connect")
            (yes if word == "yes" else no)(None)
            self.assertEqual((carrier.device, carrier.char), ("/b", None), word)
            carrier._lost()

    def test_too_many_are_left_out(self):
        account = self.person("max")
        maker = lichat_core.Rundruf(False)
        ruf = self.ruf(account, rundruf.Funk(CallBus()))
        for n in range(1, 30):
            event = ruf.core.nehmen(maker.senden(f"Werbung {n}", n))
            ruf._heard("funk", [event])
        self.assertEqual(len(self.texts(account, CALLS)), 10)
        self.assertEqual(ruf.said[-1], rundruf.FLOOD)

    def all_ways(self, *names):
        """[Ruf] in one room: each with microphone, Bluetooth and a radio."""
        hall, air, rufe = Hall(), [], []
        for name in names:
            side, radio = hall.side(), Radio(air)
            self.addCleanup(radio.close)
            ruf = self.ruf(self.person(name), rundruf.Toene(player=side, ear=side), rundruf.Funk(CallBus(), call_s=0.4), rundruf.Meshtastic(radio.where))
            rufe.append(ruf)
        self.addCleanup(GLib.source_remove, GLib.timeout_add(50, lambda: True))
        self.spin(lambda: all(r.carriers[2].bound for r in rufe))
        return rufe

    def test_all_ways_at_once_and_the_same_call_once(self):
        a, b = self.all_ways("max", "erika")
        self.assertEqual(a.said[-1], "Hört auf Töne, Morsen, Bluetooth und Funkgerät.")
        self.assertTrue(a.send("Hallo zusammen", a.ways))
        self.assertRegex(a.said[-1], "Ruft mit Tönen, noch \\d+ s.|Morst, noch")
        self.spin(lambda: a.sending is None, 8000)
        self.assertTrue(a.said[-1].startswith("Gerufen. Wer in Hörweite zuhört, liest es. Gemorst. Kein Handy"), a.said[-1])
        self.assertTrue(a.said[-1].endswith("Das Funkgerät hat es gesendet."), a.said[-1])
        b.page.done()
        got = [(m["text"].strip().lower(), m["rundruf"]) for m in b.account.chats[CALLS]["messages"]]
        self.assertEqual(sorted(got, key=lambda g: g[1] == "morseton"), [("hallo zusammen", got[0][1]), ("hallo zusammen", "morseton")], "Töne und Funk nur einmal")
        self.assertEqual([m["rundruf"] for m in a.account.chats[CALLS]["messages"]], ["alle"], "sich selbst nicht")

    def test_one_way_missing_the_others_go_on_and_it_comes_back(self):
        old, rundruf.AGAIN_S = rundruf.AGAIN_S, 1
        self.addCleanup(setattr, rundruf, "AGAIN_S", old)
        self.addCleanup(GLib.source_remove, GLib.timeout_add(50, lambda: True))
        side, bus = Hall().side(), CallBus()
        bus.on = False
        real = bus.call

        def call(name, path, interface, method, args, *rest):
            if method != "GetManagedObjects":
                return real(name, path, interface, method, args, *rest)
            answer = GLib.Variant("(a{oa{sa{sv}}})", ({"/org/bluez/hci0": {bluetooth.ADAPTER: {"Powered": GLib.Variant("b", bus.on)}}},))
            GLib.idle_add(lambda: rest[-1](bus, answer) and False)
        bus.call = call
        ruf = self.ruf(self.person("max"), rundruf.Toene(player=side, ear=side), rundruf.Funk(bus))
        self.spin(lambda: ruf.ways == ["ton", "morseton"])
        self.assertEqual(list(ruf.missing[-1]), ["Bluetooth"])
        self.assertEqual(ruf.said[-1], "Hört auf Töne und Morsen.")
        time.sleep(1.1)
        self.spin(lambda: ruf.ways == ["ton", "morseton"])
        self.assertTrue(ruf.missing[-1], "noch aus")
        bus.on = True
        self.spin(lambda: "funk" in ruf.ways, 6000)
        self.assertEqual((ruf.missing[-1], ruf.said[-1]), ({}, "Hört auf Töne, Morsen und Bluetooth."))
        for carrier in ruf.carriers:
            ruf._lost(carrier, "weg")
        self.assertIsNone(ruf.core, "erst ohne jeden Weg ist Schluss")
        self.assertIsNone(side.ear)
        self.assertFalse(bus.signals)

    def test_breaking_off_a_call(self):
        side = Hall().side()
        side.play = lambda _pcm, _done: None
        ruf = self.ruf(self.person("max"), rundruf.Toene(player=side, ear=side), rundruf.Funk(CallBus()))
        self.spin(lambda: ruf.carriers[1].looking)
        ruf.send("Hallo", ruf.ways)
        side.stop = lambda: None
        ruf.abort()
        self.assertTrue(ruf.account.chats[CALLS]["messages"][-1]["abgebrochen"])
        self.assertFalse(side.deaf or ruf.sending or ruf.carriers[1].packet or ruf.carriers[1].calling)
        self.assertTrue(ruf.said[-1].startswith("Abgebrochen. Hört auf"))
        self.assertTrue(ruf.send("Noch einmal", ["ton"]))
        ruf.close()

    def test_how_long_it_takes_and_what_does_not_fit(self):
        look = rundruf.Ruf.outlook
        self.assertRegex(look("Hallo", ["ton"])[1], r"^Dauert etwa \d+ Sekunden\.$")
        self.assertRegex(look("Hallo", ["ton", "morseton", "funk"])[1], r"^Dauert etwa 30 Sekunden: Töne \d+ s, Morsen \d+ s, Bluetooth 30 s\.$")
        self.assertEqual(look("x" * 100, ["ton", "morseton"])[1].split(". ")[-1], "Ohne Morsen, dafür ist der Text nicht geeignet.")
        self.assertEqual(look("x" * 133, ["ton", "morseton"]), (False, "Zu lang: 133 von höchstens 132 Zeichen (Umlaute und Emojis zählen mehrfach)."))
        self.assertEqual(look("x" * 81, ["morseton"]), (False, "Zu lang zum Morsen: 81 von höchstens 80 Zeichen."))

    def test_noise_does_not_keep_the_microphone_open(self):
        old, rundruf.REST_S = rundruf.REST_S, 1
        self.addCleanup(setattr, rundruf, "REST_S", old)
        side = Hall().side()
        ruf = self.ruf(self.person("max"), rundruf.Toene(player=side, ear=side))
        noise = GLib.timeout_add(100, lambda: ruf.core is None or ruf._heard("ton", [("licht", True), ("text", "E")]) or True)
        self.addCleanup(GLib.source_remove, noise)
        self.spin(lambda: ruf.core is None)
        self.assertEqual(ruf.said[-1], "Zehn Minuten war es still. LiChat hört nicht mehr zu.")



if __name__ == "__main__":
    unittest.main()
