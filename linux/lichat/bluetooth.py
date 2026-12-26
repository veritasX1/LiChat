"""The Bluetooth carrier of funk.py, through BlueZ. This side only looks and connects; the phone is the one that announces
itself. A computer announces with its fixed address (BlueZ: „Privacy“ is off by default) and could be recognised everywhere;
phones change theirs. So two computers do not find each other – they have the sound.

What the phone announces is a service id out of the conversation's key, another one every quarter of an hour (koppler.rs,
meeting). The service has one characteristic, id = service id with the last bit turned: written to it, notified by it.
No pairing: the packets are encrypted and signed off in the core, the radio link counts for nothing."""

import time
import uuid

from gi.repository import Gio, GLib

from .funk import Carrier

SLOT_S = 900
BLUEZ = "org.bluez"
DEVICE, CHAR, ADAPTER = "org.bluez.Device1", "org.bluez.GattCharacteristic1", "org.bluez.Adapter1"
OFF = "Bluetooth ist ausgeschaltet. Schalte es ein und versuch es noch einmal."


def slot(now=None):
    return int(time.time() if now is None else now) // SLOT_S


def meetings(core, now=None):
    """{service id: epoch} – the quarters before and after, too: the two clocks may differ."""
    return {str(uuid.UUID(bytes=bytes(i))): epoch for s in (slot(now) - 1, slot(now), slot(now) + 1) for epoch, i in core.treffpunkt(s)}


def characteristic(service):
    return str(uuid.UUID(int=uuid.UUID(service).int ^ 1))


class Search:
    """BlueZ looks around – one call at a time: it refuses to begin while it is still ending the search before (Michelle 26.12.:
    every search ended after a minute). It also ends properly when nobody waits for the answer any more. The connection to the bus
    is one for the whole program, so what an earlier search left behind counts, too. found(): it looks · failed(): it does not."""
    AGAIN_MS, TRIES = 1000, 6

    def __init__(self, bus, adapter, found, failed):
        self.bus, self.adapter, self.found, self.failed = bus, adapter, found, failed
        self.wanted = None                            # makes the filter; None: not to look
        self.on = self.busy = self.stale = False
        self.tries = self.timer = 0

    def look(self, wanted):
        self.wanted, self.tries = wanted, 0
        self._step()

    def renew(self):
        self.stale = self.on
        self._step()

    def _call(self, method, args, then):
        def done(bus, result):
            try:
                bus.call_finish(result)
                fine = True
            except GLib.Error:
                fine = False
            then(fine)
        self.bus.call(BLUEZ, self.adapter, ADAPTER, method, args, None, Gio.DBusCallFlags.NONE, 20000, None, done)

    def _step(self):
        if self.busy:
            return
        if self.on and (self.wanted is None or self.stale):
            self.busy = True
            self._call("StopDiscovery", None, self._ended)
        elif not self.on and self.wanted is not None and not self.timer:
            self.busy = True
            self._call("SetDiscoveryFilter", GLib.Variant("(a{sv})", (self.wanted(),)),
                       lambda fine: self._call("StartDiscovery", None, self._begun) if fine else self._begun(False))

    def _ended(self, _fine):
        self.busy = self.on = self.stale = False
        self._step()

    def _begun(self, fine):
        self.busy, self.on = False, fine
        if fine:
            self.tries = 0
            if self.wanted is not None:
                self.found()
        elif self.wanted is not None:
            self.tries += 1
            if self.tries >= self.TRIES:
                self.wanted = None
                self.failed()
                return
            self.timer = GLib.timeout_add(self.AGAIN_MS, self._again)
            return
        self._step()

    def _again(self):
        self.timer = 0
        if not self.busy and self.wanted is not None:
            self.on = self.stale = True               # perhaps one is still running: end it first
        self._step()
        return False


class Bluetooth(Carrier):
    def __init__(self, bus=None):
        self.bus = bus
        self.turn = 0
        self.objects = {}            # path → {interface: {property: value}}
        self.adapter = self.device = self.char = None
        self.search = None
        self.subscriptions, self.timer = [], 0
        self.queue, self.writing = [], False

    def start(self, core, linked, got, over):
        self.turn += 1
        self.core, self.linked, self.got, self.over = core, linked, got, over
        try:
            self.bus = self.bus or Gio.bus_get_sync(Gio.BusType.SYSTEM)
        except GLib.Error:
            GLib.idle_add(lambda: over("Bluetooth ist auf diesem Rechner nicht erreichbar") and False)
            return
        for name, member, what in (("org.freedesktop.DBus.ObjectManager", "InterfacesAdded", self._added),
                                   ("org.freedesktop.DBus.ObjectManager", "InterfacesRemoved", self._removed),
                                   ("org.freedesktop.DBus.Properties", "PropertiesChanged", self._changed)):
            self.subscriptions.append(self.bus.signal_subscribe(BLUEZ, name, member, None, None, Gio.DBusSignalFlags.NONE,
                                                                lambda _b, _s, path, _i, _m, args, what=what: what(path, *args.unpack())))
        self._call("/", "org.freedesktop.DBus.ObjectManager", "GetManagedObjects", None, self._objects,
                   lambda _e: self._fail("Bluetooth ist auf diesem Rechner nicht erreichbar"))

    def stop(self):
        self.turn += 1
        for s in self.subscriptions:
            self.bus.signal_unsubscribe(s)
        self.subscriptions.clear()
        if self.timer:
            GLib.source_remove(self.timer)
            self.timer = 0
        self._look(False)
        self.search = None
        if self.device:
            self._forget(self.device)
        self.device = self.char = None
        self.objects, self.queue, self.writing = {}, [], False

    # ---------------------------------------------------------------- the bus

    def _call(self, path, interface, method, args, then=lambda _r: None, failed=lambda _e: None, timeout=20000):
        turn = self.turn

        def done(bus, result):
            try:
                answer = bus.call_finish(result).unpack()
            except GLib.Error as error:
                if turn == self.turn:
                    failed(error)
                return
            if turn == self.turn:
                then(answer)
        self.bus.call(BLUEZ, path, interface, method, args, None, Gio.DBusCallFlags.NONE, timeout, None, done)

    def _fail(self, reason):
        over = self.over
        self.stop()
        over(reason)

    def _objects(self, answer):
        self.objects = answer[0]
        self.adapter = next((p for p, i in sorted(self.objects.items()) if ADAPTER in i), None)
        if self.adapter is None:
            self._fail("Dieser Rechner hat kein Bluetooth")
        elif not self.objects[self.adapter][ADAPTER].get("Powered"):
            self._fail(OFF)                      # switching it on is for the person to do
        else:
            turn = self.turn
            self.search = Search(self.bus, self.adapter, lambda: turn == self.turn and [self._seen(p) for p in list(self.objects)],
                                 lambda: turn == self.turn and self._fail("Bluetooth kann gerade nicht suchen. Versuch es noch einmal."))
            self._look(True)
            self.timer = GLib.timeout_add_seconds(60, self._minute)

    def _added(self, _manager, path, interfaces):
        self.objects.setdefault(path, {}).update(interfaces)
        self._seen(path)

    def _removed(self, _manager, path, interfaces):
        for name in interfaces:
            self.objects.get(path, {}).pop(name, None)
        # its service gone, the link still up: „Fertig“ over there, or its app has ended
        if path == self.device and DEVICE in interfaces or path == self.char and CHAR in interfaces:
            self._lost()

    def _changed(self, path, interface, values, _gone):
        self.objects.setdefault(path, {}).setdefault(interface, {}).update(values)
        if path == self.adapter and interface == ADAPTER and values.get("Powered") is False:
            self._fail(OFF)
        elif path == self.char and interface == CHAR and "Value" in values:
            self.got(bytes(values["Value"]))
        elif path == self.device and interface == DEVICE:
            if values.get("ServicesResolved"):
                self._resolved()
            elif values.get("Connected") is False:
                self._lost()
        elif interface == DEVICE:
            self._seen(path)

    # ---------------------------------------------------------------- finding and connecting

    def _wanted(self):
        return {"UUIDs": GLib.Variant("as", list(meetings(self.core))), "Transport": GLib.Variant("s", "le")}

    @property
    def looking(self):
        return self.search is not None and self.search.wanted is not None

    def _look(self, on):
        if self.search and on != self.looking:
            self.search.look(self._wanted if on else None)

    def _minute(self):
        if self.device is None and self.looking:             # the ids of the next quarter
            self.search.renew()
        return True

    def _seen(self, path):
        """RSSI: heard just now, not remembered from before."""
        device = self.objects.get(path, {}).get(DEVICE)
        if self.device or not self.looking or not device or "RSSI" not in device:
            return
        if not set(device.get("UUIDs", [])) & set(meetings(self.core)):
            return
        self.device = path
        self._look(False)
        self._call(path, DEVICE, "Connect", None, lambda _r: self._resolved() if self.objects[path][DEVICE].get("ServicesResolved") else None,
                   lambda _e: self._lost())

    def _resolved(self):
        """The newest epoch both know."""
        if self.char:
            return
        known, best = meetings(self.core), None
        for path, interfaces in self.objects.items():
            char = interfaces.get(CHAR)
            if char and path.startswith(self.device + "/"):
                service = characteristic(char["UUID"])
                if service in known and (best is None or known[service] > best[0]):
                    best = known[service], path
        if best is None:
            self._lost()
            return
        self.char = best[1]
        self._call(self.char, CHAR, "StartNotify", None, lambda _r: self.linked(best[0]), lambda _e: self._lost())

    def _forget(self, path):
        """Nothing of a stranger's phone stays in the system's list – unless the person has paired it."""
        device = self.objects.get(path, {}).get(DEVICE, {})
        if device.get("Paired") or device.get("Trusted"):
            self._call(path, DEVICE, "Disconnect", None)
        else:
            self._call(self.adapter, ADAPTER, "RemoveDevice", GLib.Variant("(o)", (path,)))

    def _lost(self):
        if self.device is None:
            return
        path, self.device, self.char = self.device, None, None
        self.queue, self.writing = [], False
        self._forget(path)
        self.objects.pop(path, None)
        self.linked(None)
        turn = self.turn

        def again():
            if turn == self.turn and self.device is None:
                self._look(True)
            return False
        GLib.timeout_add(1000, again)

    # ---------------------------------------------------------------- packets

    def again(self):
        self._lost()

    def send(self, packet):
        self.queue.append(bytes(packet))
        self._write()

    def _write(self):
        if self.writing or not self.queue or not self.char:
            return
        self.writing = True

        def next_one(_answer):
            self.writing = False
            self._write()
        self._call(self.char, CHAR, "WriteValue", GLib.Variant("(aya{sv})", (self.queue.pop(0), {"type": GLib.Variant("s", "request")})),
                   next_one, lambda _e: self._lost())
