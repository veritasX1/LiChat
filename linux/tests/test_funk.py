"""Card 9dc45951: messages by Bluetooth. The air is a pair of carriers, the packets are real ones out of the core; BlueZ is
played by a little bus. Invented people."""
import unittest
import uuid

from gi.repository import GLib

from test_account import Base

from lichat import bluetooth, funk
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


class Side:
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

    def spin(self, until, ms=3000):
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


if __name__ == "__main__":
    unittest.main()
