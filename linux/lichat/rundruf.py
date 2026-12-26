"""„Rundruf“ (9794eef5): a short text to everybody nearby who listens, as tones or by Bluetooth. Not encrypted, no name or account in
it (core/src/rundruf.rs), nothing over the network. Heard only while the bar in the conversation „Rundruf“ is open.

By Bluetooth a phone announces two service ids: OPEN + zeros while it listens, CALL + the call's number for as long as it calls.
Whoever finds a new number connects and reads the text; a computer, which announces nothing (bluetooth.py), finds the listening phones
and writes its call to them. So two computers do not hear each other – they have the tones."""

import os
import time
import uuid

from gi.repository import GLib

from . import bluetooth, lichat_core, ton
from .account import CALLS
from .bluetooth import ADAPTER, CHAR, DEVICE, characteristic

CALL, OPEN = "6c696368-6174-4b72-8275-", "6c696368-6174-4b72-8276-"          # + four digits 0 and eight of the number
OPEN_ID = OPEN + "0" * 12
CALL_S = 30              # how long a call goes out by Bluetooth
LINK_MS = 10000          # a stranger's device gets no longer than that
LATER_S = 10
FLOOD = "Zu viele Rundrufe auf einmal. Einige werden ausgelassen."


def call_number(service):
    """The number of the call a service id stands for, or None."""
    service = service.lower()
    return int(service[-8:], 16) if service.startswith(CALL + "0000") and len(service) == 36 else None


class Toene:
    way, ready, rest = "ton", "Hört zu …", "Zehn Minuten Ruhe – das Mikrofon ist wieder aus."

    def __init__(self, level=lambda _loud: None, player=None, ear=None):
        self.level, self.player, self.ear = level, player or ton.Player(), ear or ton.Listener()

    def start(self, core, heard, over, _tell):
        self.core = core
        self.ear.start(heard, lambda error: over(error or "Das Mikrofon ist wieder aus."), self.level, seconds=None, ear=core)

    def send(self, packet, done):
        sound = lichat_core.Rundruf.klang(packet)
        self.ear.deaf = True

        def played(error):
            self.ear.deaf = False
            done(error, "Gerufen. Wer in Hörweite auf Empfang ist, liest es.")
        self.player.play(sound, played)
        return f"Ruft, etwa {max(1, round(len(sound) / 96000))} s …"

    def stop(self):
        self.player.stop()
        self.ear.stop()


class Funk(bluetooth.Bluetooth):
    way, ready, rest = "funk", "Auf Empfang.", "Zehn Minuten Ruhe – Bluetooth ist für LiChat wieder aus."

    def __init__(self, bus=None, call_s=CALL_S):
        super().__init__(bus)
        self.call_s, self.known, self.later = call_s, set(), {}
        self.packet, self.done, self.reached, self.task = None, None, set(), None
        self.limit = self.calling = 0

    def start(self, core, heard, over, tell):
        self.tell = tell
        self.heard = heard
        super().start(core, lambda _epoch: None, lambda packet: None, over)

    def _wanted(self):
        return {"Transport": GLib.Variant("s", "le")}          # BlueZ cannot look for the beginning of an id

    def send(self, packet, done):
        self.packet, self.done, self.reached = bytes(packet), done, set()

        def over():
            self.calling = 0
            self._called()
            return False
        self.calling = GLib.timeout_add(int(self.call_s * 1000), over)
        for path in list(self.objects):
            self._seen(path)
        return self._how_far()

    @staticmethod
    def _got_it(n):
        return "hat es ein Handy bekommen" if n == 1 else f"haben es {n} Handys bekommen"

    def _how_far(self):
        n = len(self.reached)
        return "Ruft …" if not n else f"Ruft … Bisher {self._got_it(n)}."

    def _called(self):
        done, n, self.packet, self.done = self.done, len(self.reached), None, None
        if done:
            done(None, f"Gerufen. In der Nähe {self._got_it(n)}." if n else "Kein Handy in der Nähe ist auf Empfang.")

    def stop(self):
        for name in ("limit", "calling"):
            if getattr(self, name):
                GLib.source_remove(getattr(self, name))
                setattr(self, name, 0)
        self.packet = self.done = self.task = None
        super().stop()

    def _seen(self, path):
        device = self.objects.get(path, {}).get(DEVICE)
        if self.device or not self.looking or not device or "RSSI" not in device or self.later.get(path, 0) > time.monotonic():
            return
        ids = [str(i).lower() for i in device.get("UUIDs", [])]
        call = next((i for i in ids if call_number(i) is not None and call_number(i) not in self.known), None)
        if call:
            self.task = ("ReadValue", call)
        elif self.packet and OPEN_ID in ids and path not in self.reached:
            self.task = ("WriteValue", OPEN_ID)
        else:
            return
        self.device = path
        self._look(False)
        self.limit = GLib.timeout_add(LINK_MS, self._too_long)
        self._call(path, DEVICE, "Connect", None, lambda _r: self._resolved() if self.objects[path][DEVICE].get("ServicesResolved") else None,
                   lambda _e: self._lost())

    def _too_long(self):
        self.limit = 0
        self._lost()
        return False

    def _resolved(self):
        if self.char:
            return
        method, service = self.task
        self.char = next((p for p, i in self.objects.items() if p.startswith(self.device + "/") and i.get(CHAR, {}).get("UUID", "").lower() == characteristic(service)), None)
        if self.char is None:
            self._lost()
        elif method == "ReadValue":
            def read(answer):
                event = self.core.nehmen(bytes(answer[0]))
                read_it = bool(event) and event[0] == "ruf"
                if read_it:          # not for rubbish: somebody else could hide the real call behind its number
                    self.known.add(call_number(service))
                self._lost(read_it)
                if event:
                    self.heard([event])
            self._call(self.char, CHAR, method, GLib.Variant("(a{sv})", ({},)), read, lambda _e: self._lost())
        else:
            def wrote(_answer, path=self.device, packet=self.packet):
                if packet == self.packet:
                    self.reached.add(path)
                    self.tell(self._how_far())
                self._lost(True)
            if self.packet is None:
                self._lost(True)
                return
            self._call(self.char, CHAR, method, GLib.Variant("(aya{sv})", (self.packet, {"type": GLib.Variant("s", "request")})), wrote, lambda _e: self._lost())

    def _lost(self, fine=False):
        if self.device is None:
            return
        if self.limit:
            GLib.source_remove(self.limit)
            self.limit = 0
        path, self.device, self.char = self.device, None, None
        if not fine:
            self.later[path] = time.monotonic() + LATER_S
        self._forget(path)
        self.objects.pop(path, None)
        turn = self.turn

        def again():
            if turn == self.turn and self.device is None:
                self._look(True)
            return False
        GLib.timeout_add(300, again)


class Ruf:
    """The open conversation „Rundruf“. show(text) · news(): the transcript has changed · calling(on) · over(reason): it ended by itself."""
    CHARS = lichat_core.Rundruf.TEXT
    REST_S = 600

    def __init__(self, account, carrier, show, news, calling, over):
        self.account, self.carrier, self.cid = account, carrier, CALLS
        self.show, self.news, self.calling, self.over = show, news, calling, over
        self.core, self.sending, self.quiet, self.coming = None, False, 0, False

    def open(self):
        try:
            self.core = lichat_core.Rundruf(self.carrier.way == "ton")
        except ValueError:
            self._fail("Das Mikrofon hört schon zu. Versuch es gleich noch einmal.")
            return
        self.show(self.carrier.ready)
        self.rest()
        self.carrier.start(self.core, self._heard, self._fail, self.show)

    def rest(self):
        """Something is going on: the ten minutes begin anew."""
        if self.quiet:
            GLib.source_remove(self.quiet)
            self.quiet = 0

        def enough():
            self.quiet = 0
            self._fail(self.carrier.rest)
            return False
        if self.core:
            self.quiet = GLib.timeout_add_seconds(self.REST_S, enough)

    def _fail(self, reason):
        self.close()
        self.over(reason)

    def _heard(self, events):
        for what, text in events:
            if what == "ruf":
                self.rest()
                self.coming = False
                self.account.call_note(text, False, self.carrier.way)
                self.news()
                self.show("Rundruf empfangen." if not self.sending else "Rundruf empfangen, deiner läuft noch …")
            elif what == "zuviel":
                self.show(FLOOD)
            elif what == "ton" and not self.sending:
                if text or self.coming:
                    self.show("Ein Ton kommt an …" if text else self.carrier.ready)
                self.coming = bool(text)

    @staticmethod
    def problem(text):
        """Why this cannot be called, or None."""
        size = len(text.encode())
        return f"Zu lang: {size} von höchstens {Ruf.CHARS} Zeichen (Umlaute und Emojis zählen mehrfach)." if size > Ruf.CHARS else None

    def send(self, text):
        """→ whether it goes out."""
        if self.core is None or self.sending:
            return False
        # another object than the one that listens on the microphone's thread
        maker = self.core if self.carrier.way == "funk" else lichat_core.Rundruf(False)
        packet = maker.senden(text, int.from_bytes(os.urandom(4), "big"))
        if packet is None:
            return False
        self.rest()
        self.sending = True
        self.account.call_note(text, True, self.carrier.way)
        self.calling(True)
        self.news()

        def done(error, said):
            self.sending = False
            self.calling(False)
            self.show(error or said)
        self.show(self.carrier.send(packet, done))
        return True

    def close(self):
        if self.quiet:
            GLib.source_remove(self.quiet)
            self.quiet = 0
        if self.core is None:
            return
        self.core, self.sending = None, False
        self.carrier.stop()
