"""„Rundruf“ (9794eef5, a3c94ea7): a room everybody nearby can call into, as tones, in Morse, by Bluetooth or by a Meshtastic radio. It
listens to all of them at once. Not encrypted, no name or account in it (core/src/rundruf.rs), nothing over the network. Heard only
while the bar in the conversation „Rundruf“ is open. The same steps as in Android's Rundruf.kt.

By Bluetooth a phone announces two service ids: OPEN + zeros while it listens, CALL + the call's number for as long as it calls.
Whoever finds a new number connects and reads the text; a computer, which announces nothing (bluetooth.py), finds the listening phones
and writes its call to them. So two computers do not hear each other – they have the tones."""

import os
import threading
import time

from gi.repository import GLib

from . import bluetooth, licht, lichat_core, mesh, ton
from .account import CALLS
from .bluetooth import ADAPTER, CHAR, DEVICE, characteristic

CALL, OPEN = "6c696368-6174-4b72-8275-", "6c696368-6174-4b72-8276-"          # + four digits 0 and eight of the number
OPEN_ID = OPEN + "0" * 12
CALL_S = 30              # how long a call goes out by Bluetooth
LINK_MS = 10000          # a stranger's device gets no longer than that
LATER_S = 10
REST_S = 600
AGAIN_S = 10             # so often a way that was lost is tried again
ORDER = ("ton", "morseton", "funk", "mesh")          # in this order they go out
SOUNDS = ("ton", "morseton")                          # one after the other, the radios meanwhile
NAMES = {"ton": "Töne", "morseton": "Morsen", "funk": "Bluetooth", "mesh": "Funkgerät", "alle": "Alle Wege"}
FLOOD = "Zu viele Rundrufe auf einmal. Einige werden ausgelassen."


def call_number(service):
    """The number of the call a service id stands for, or None."""
    service = service.lower()
    return int(service[-8:], 16) if service.startswith(CALL + "0000") and len(service) == 36 else None


def listing(names):
    return " und ".join([", ".join(names[:-1])] * (len(names) > 1) + names[-1:])


class Kern:
    """One object for all ways, so that the same call by tones and by Bluetooth stands there once. The microphone listens on a thread
    of its own, and lichat_core.Rundruf does not take two at a time. A piece of sound takes a millisecond."""

    def __init__(self, sound):
        """ValueError: too many listen already."""
        self.core, self.morse, self.lock = lichat_core.Rundruf(sound), lichat_core.MorseOhr() if sound else None, threading.Lock()

    def hoeren(self, pcm):
        """Tones and Morse from the same microphone: ruf, zuviel, ton · licht, text."""
        with self.lock:
            return self.core.hoeren(pcm) + self.morse.hoeren(pcm)

    def nehmen(self, packet):
        with self.lock:
            return self.core.nehmen(packet)

    def senden(self, text, number):
        with self.lock:
            return self.core.senden(text, number)


# What carries calls, by one or more [ways]. start(core, heard, over, tell): heard(events) as from Kern; over(reason): it is lost;
# tell(text): how far a call of mine is. send(way, text, packet, done): done(error or None, else what to say). cancel(): what goes out
# ends, listening goes on. back(then): after it was lost, then(whether another try is worth it). Nothing comes after stop().

class Toene:
    """One microphone for both, deaf while this computer sounds itself."""
    ways = SOUNDS

    def __init__(self, level=lambda _loud: None, player=None, ear=None):
        self.level, self.player, self.ear = level, player or ton.Player(), ear or ton.Listener()

    def start(self, core, heard, over, _tell):
        self.ear.start(heard, lambda error: over(error or "Das Mikrofon ist wieder aus."), self.level, seconds=None, ear=core)

    def back(self, then):
        then(False)

    def send(self, way, text, packet, done):
        sound = lichat_core.Rundruf.klang(packet) if way == "ton" else lichat_core.morse_klang(lichat_core.morse_zeiten(text))
        self.ear.deaf = True

        def played(error):
            self.ear.deaf = False
            done(error, "Gerufen. Wer in Hörweite zuhört, liest es." if way == "ton" else "Gemorst.")
        self.player.play(sound, played)

    def cancel(self):
        self.player.stop()
        self.ear.deaf = False

    def stop(self):
        self.player.stop()
        self.ear.stop()


class Funk(bluetooth.Bluetooth):
    ways = ("funk",)

    def __init__(self, bus=None, call_s=CALL_S):
        super().__init__(bus)
        self.call_s, self.known, self.later = call_s, set(), {}
        self.packet, self.done, self.reached, self.task = None, None, set(), None
        self.limit = self.calling = 0

    def start(self, core, heard, over, tell):
        self.tell = tell
        self.heard = heard
        super().start(core, lambda _epoch: None, lambda packet: None, over)

    def back(self, then):
        """Whether it is switched on again."""
        if self.bus is None:
            then(False)
            return

        def seen(answer):
            adapter = next((i[ADAPTER] for _, i in sorted(answer[0].items()) if ADAPTER in i), {})
            then(bool(adapter.get("Powered")))
        self._call("/", "org.freedesktop.DBus.ObjectManager", "GetManagedObjects", None, seen, lambda _e: then(False))

    def _wanted(self):
        return {"Transport": GLib.Variant("s", "le")}          # BlueZ cannot look for the beginning of an id

    def send(self, _way, _text, packet, done):
        self.packet, self.done, self.reached = bytes(packet), done, set()

        def over():
            self.calling = 0
            self._called()
            return False
        self.calling = GLib.timeout_add(int(self.call_s * 1000), over)
        for path in list(self.objects):
            self._seen(path)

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

    def cancel(self):
        if self.calling:
            GLib.source_remove(self.calling)
            self.calling = 0
        self.packet = self.done = None

    def stop(self):
        self.cancel()
        if self.limit:
            GLib.source_remove(self.limit)
            self.limit = 0
        self.task = self.core = None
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

        def connected(_answer):          # late, when another phone's turn has come: it changes nothing any more (53f106f7)
            if self.device == path and self.objects.get(path, {}).get(DEVICE, {}).get("ServicesResolved"):
                self._resolved()
        self._call(path, DEVICE, "Connect", None, connected, lambda _e: self._lost() if self.device == path else None)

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


class Meshtastic(mesh.Mesh):
    """The packet as it is, to all radios. Nobody has to answer a call to everybody."""
    ways, SENT_S = ("mesh",), 10

    def __init__(self, where, line=mesh.Line):
        super().__init__(where, lambda _t: None, line)
        self.bound, self.done = False, None

    def start(self, core, heard, over, _tell):
        self.stop()

        def seen(event):
            kind, value = event
            if kind == "bereit":
                self.bound = bool(value)
                if not value:
                    self.stop()
                    over(mesh.NO_REGION)
            elif kind == "paket":
                event = core.nehmen(bytes(value))
                if event:
                    heard([event])
            elif kind == "gehört" or kind == "fehler" and value != mesh.NOT_HEARD:
                self._through(None if kind == "gehört" else mesh.why(value))
        self._run(seen, over)

    def back(self, then):
        then(False)

    def _through(self, error):
        done, self.done = self.done, None
        if done:
            done(error, "Gerufen. Das Funkgerät hat es gesendet.")

    def send(self, _way, _text, packet, done):
        if not self.bound:
            done("Das Funkgerät ist noch nicht bereit.", "")
            return
        self.done = done
        super().send(packet)

        def enough():
            if self.done is done:
                self._through(None)
            return False
        GLib.timeout_add_seconds(self.SENT_S, enough)

    def cancel(self):
        self.done = None

    def stop(self):
        self.bound, self.done = False, None
        super().stop()


class Ruf:
    """The open conversation „Rundruf“, by all [carriers]; one that is missing does not stop the others. show(text) · news(): the
    transcript has changed · calling(on): a call of mine is under way · over(reason): it ended by itself · without({name: why}): what is
    missing. Everything in the main loop."""
    CHARS = lichat_core.Rundruf.TEXT

    def __init__(self, account, carriers, show, news, calling, over, without=lambda _missing: None):
        self.account, self.carriers, self.cid = account, carriers, CALLS
        self.show, self.news, self.calling, self.over, self.without = show, news, calling, over, without
        self.core, self.quiet, self.coming = None, 0, False
        self.opened = 0              # one more with every open() and close(): what an earlier one left behind says nothing
        self.turn = 0                # one more with every call of mine, and when it is over
        self.sending = None          # the bubble of the call under way
        self.waiting, self.ticking, self.gone = {}, False, {}
        self.page = licht.Mitschrift(self._write, lambda: self.news(), "", "Morsezeichen erkannt, liest …")

    @property
    def ways(self):
        """By which ways a call can go out now."""
        return [w for c in self.carriers if c not in self.gone for w in c.ways]

    @property
    def ready(self):
        return f"Hört auf {listing([NAMES[w] for w in self.ways])}."

    def open(self):
        self.opened += 1
        opened, self.gone, self.coming = self.opened, {}, False
        try:
            self.core = Kern(any("ton" in c.ways for c in self.carriers))
        except ValueError:
            self.core = Kern(False)
            self.gone = {c: "Das Mikrofon hört schon zu." for c in self.carriers if "ton" in c.ways}
        self.core.core.kennt(getattr(self.account, "calls_read", []))
        self.rest()
        for carrier in self.carriers:
            if carrier not in self.gone and opened == self.opened:
                self._begin(carrier)
        if opened != self.opened:
            return
        if not self.ways:
            self._end()
            return
        self._missing()
        self.show(self.ready)

    def _begin(self, carrier):
        # no core in these: the microphone's callbacks live long, and there are only a few ears
        opened = self.opened
        carrier.start(self.core, lambda events: opened == self.opened and self._heard(carrier.ways[0], events),
                      lambda reason: opened == self.opened and self._lost(carrier, reason),
                      lambda text: opened == self.opened and self.sending and not self.ticking and self.show(text))

    def _missing(self):
        self.without({listing([NAMES[w] for w in c.ways]): "Es ist ausgeschaltet. Schalte es ein, dann ist es wieder dabei." if why == bluetooth.OFF else why
                      for c, why in self.gone.items()})

    def _lost(self, carrier, reason):
        if carrier in self.gone:
            return
        carrier.stop()
        self.gone[carrier] = reason
        opened = self.opened
        for way in [w for w in self.waiting if w in carrier.ways]:
            self.waiting[way](reason, "")
        if opened != self.opened:
            return
        if not self.ways:
            self._end()
            return
        self._missing()
        if not self.sending:
            self.show(self.ready)
        GLib.timeout_add_seconds(AGAIN_S, self._again, carrier, self.opened)

    def _again(self, carrier, opened):
        def then(worth):
            if opened != self.opened:
                return
            if not worth:
                GLib.timeout_add_seconds(AGAIN_S, self._again, carrier, opened)
                return
            del self.gone[carrier]
            self._begin(carrier)
            if opened == self.opened and carrier not in self.gone:
                self._missing()
                if not self.sending:
                    self.show(self.ready)
        if opened == self.opened:
            carrier.back(then)
        return False

    def _end(self):
        why = next(iter(self.gone.values()), "Zurzeit geht hier kein Weg.")
        self.close()
        self.over(why)

    def rest(self):
        """Something is going on: the ten minutes begin anew."""
        if self.quiet:
            GLib.source_remove(self.quiet)
            self.quiet = 0

        def enough():
            self.quiet = 0
            self.close()
            self.over("Zehn Minuten war es still. LiChat hört nicht mehr zu.")
            return False
        if self.core:
            self.quiet = GLib.timeout_add_seconds(REST_S, enough)

    def _write(self, text, mid, last):
        """Morse grows sign by sign: kept on disk at the beginning and at the end only."""
        if mid is None:
            return self.account.call_note(text, False, "morseton")
        return self.account.morse_note(CALLS, text, False, mid, save=last)

    def _heard(self, way, events):
        for what, value in events:
            if what == "ruf":
                self.rest()
                self.coming = False
                self.account.call_note(value, False, way)
                self.news()
                self.show("Rundruf empfangen, deiner läuft noch …" if self.sending else "Rundruf empfangen.")
            elif what == "zuviel":
                self.show(FLOOD)
            elif what == "ton":
                if not self.sending and (value or self.coming):
                    self.show("Ein Ton kommt an …" if value else self.ready)
                self.coming = bool(value) and not self.sending
            else:
                said = self.page.seen((what, value))
                if self.page.mid:          # noise does not keep the microphone open
                    self.rest()
                if said is not None and not self.sending and not self.coming:
                    self.show(said or self.ready)

    # ---------------------------------------------------------------- calling

    @staticmethod
    def problem(text, way="ton"):
        """Why this cannot go out that way, or None."""
        text = text.strip()
        if way == "morseton":
            return f"Zu lang zum Morsen: {len(text)} von höchstens {licht.Morsen.CHARS} Zeichen." if len(text) > licht.Morsen.CHARS \
                else "Daran gibt es nichts zu morsen." if text and not lichat_core.morse_zeiten(text) else None
        size = len(text.encode())
        return f"Zu lang: {size} von höchstens {Ruf.CHARS} Zeichen (Umlaute und Emojis zählen mehrfach)." if size > Ruf.CHARS else None

    @staticmethod
    def seconds(text, way):
        """About how long it takes."""
        text = text.strip()
        if way == "ton":
            packet = lichat_core.Rundruf(False).senden(text, 1)
            return max(1, round(len(lichat_core.Rundruf.klang(packet)) / 96000)) if packet else 0
        if way == "morseton":
            return max(1, round(sum(lichat_core.morse_zeiten(text) or ()) / 1000))
        return CALL_S if way == "funk" else 2

    @classmethod
    def outlook(cls, text, chosen):
        """(whether it can go out, how long it takes or why not) – before anything sounds."""
        fits = [w for w in chosen if cls.problem(text, w) is None]
        if not fits:
            return False, cls.problem(text, chosen[0]) if chosen else ""
        each = {w: cls.seconds(text, w) for w in fits}
        whole = max(sum(s for w, s in each.items() if w in SOUNDS), max((s for w, s in each.items() if w not in SOUNDS), default=0))
        said = f"Dauert etwa {licht.words(whole)}" + (": " + ", ".join(f"{NAMES[w]} {s} s" for w, s in each.items()) if len(each) > 1 else "") + "."
        return True, said + "".join(f" Ohne {NAMES[w]}, dafür ist der Text nicht geeignet." for w in chosen if w not in fits)

    def send(self, text, ways):
        """→ whether it goes out: sounds one after the other, the radios meanwhile."""
        text = text.strip()
        chosen = [w for w in ORDER if w in ways and w in self.ways and self.problem(text, w) is None]
        if self.core is None or self.sending or not chosen or not text:
            return False
        packet = self.core.senden(text, int.from_bytes(os.urandom(4), "big"))
        if packet is None and chosen != ["morseton"]:
            return False
        self.rest()
        self.page.done()
        self.coming = False
        self.turn += 1
        turn, results, sounds = self.turn, {}, [w for w in chosen if w in SOUNDS]
        self.sending = self.account.call_note(text, True, "alle" if len(ways) > 1 else chosen[0])
        self.calling(True)
        self.news()

        def through(way):
            if len(results) < len(chosen):
                if not self.ticking and way in SOUNDS:
                    self.show(f"Ruft noch per {listing([NAMES[w] for w in chosen if w not in results])} …")
                return
            self.turn += 1
            self.sending = None
            self.calling(False)
            self.show(self._outcome({w: results[w] for w in chosen}))

        def go(way, then=lambda: None):
            def done(error, said):
                if turn == self.turn and way not in results:
                    self.waiting.pop(way, None)
                    results[way] = error, said
                    then()
                    through(way)
            self.waiting[way] = done
            carrier = next((c for c in self.carriers if way in c.ways and c not in self.gone), None)
            if carrier is None:
                done("Der Weg ist gerade nicht da.", "")
            else:
                carrier.send(way, text, packet, done)

        def next_sound():
            if not sounds:
                return
            way = sounds.pop(0)
            mark = self.ticking = object()
            ends = time.monotonic() + self.seconds(text, way) + 0.5

            def count():
                if turn != self.turn or self.ticking is not mark:
                    return False
                left = int(ends - time.monotonic() + 0.99)
                self.show(f"{'Morst' if way == 'morseton' else 'Ruft mit Tönen'}, noch {left} s." if left > 0 else "Gleich fertig …")
                return left > 0

            def then():
                self.ticking = False
                next_sound()
            if count():
                GLib.timeout_add(1000, count)
            go(way, then)
        radios = [w for w in chosen if w not in SOUNDS]
        if not sounds:
            self.show(f"Ruft per {listing([NAMES[w] for w in radios])} …")
        for way in radios:
            go(way)
        if turn == self.turn:
            next_sound()
        return True

    @staticmethod
    def _outcome(results):
        if len(results) == 1:
            error, said = next(iter(results.values()))
            return error or said
        failed = {}
        for way, (error, _) in results.items():
            if error:
                failed.setdefault(error, []).append(NAMES[way])
        if sum(map(len, failed.values())) == len(results):
            return " ".join(failed)
        return " ".join(["Gerufen."] + [w for w in (said.removeprefix("Gerufen.").strip() for error, said in results.values() if not error) if w]
                        + [f"Nicht mit {listing(names)}: {error}" for error, names in failed.items()])

    def _broken(self):
        self.turn += 1
        mid, self.sending, self.ticking = self.sending, None, False
        self.waiting.clear()
        self.account.morse_broken(CALLS, mid)
        self.calling(False)
        self.news()

    def abort(self):
        """„Rundruf abbrechen“: quiet at once, it goes on listening."""
        if self.sending:
            for carrier in self.carriers:
                if carrier not in self.gone:
                    carrier.cancel()
            self._broken()
            self.show(f"Abgebrochen. {self.ready}")

    def close(self):
        if self.quiet:
            GLib.source_remove(self.quiet)
            self.quiet = 0
        if self.core is None:
            return
        self.opened += 1
        with self.core.lock:          # opened again while a call still goes on: it stands there once
            self.account.calls_read = self.core.core.gelesen()
        self.core = None
        for carrier in self.carriers:
            carrier.stop()
        self.page.done()
        if self.sending:
            self._broken()
