"""Messages without a network by Bluetooth or light (9dc45951): the packets of the sound coupling (core/src/koppler.rs),
carried by radio or flashes. A Talk does not know what carries it – see bluetooth.py and licht.py.

A carrier: start(core, linked, got, over) · linked(epoch or None): the other device is there, both know this epoch · got(packet) ·
over(reason): it cannot go on · send(packet) · again():
nobody answers on this link, drop it and look again · stop(). Everything in the main loop, nothing after stop()."""

from gi.repository import GLib

WAIT_MS = 3000            # for the answer to a whole message
PART_MS = 1500            # the next part should be here
NO_ANSWER = "Keine Bestätigung. Die Nachricht geht über das Netz, sobald es da ist."
REST_S = 600              # nobody writes: the radio goes off


class Carrier:
    """What is the same for most of them. [finds]: finding each other tells which epoch both know; if not, the last one the
    other was heard in counts."""
    way, tries, finds = "funk", 4, True
    searching, ready = "Sucht in der Nähe …", "Verbunden."
    rest = "Zehn Minuten war es still. LiChat hat Bluetooth wieder losgelassen."

    def patience(self, _packets):
        """How long the answer to these may take, in ms."""
        return WAIT_MS


class Talk:
    """show(text, busy), news(list), over(reason), run(job): as in koppler.Talk."""

    def __init__(self, account, cid, show, news, over, run, carrier):
        self.account, self.cid, self.carrier = account, cid, carrier
        self.show, self.news, self.over, self.run = show, news, over, run
        self.core = None
        self.epoch = None            # of the link; None: nobody there
        self.sending = None
        self.silent = False
        self.known = set()
        self.timers = {}

    def open(self):
        self.core = self.account.sound_open(self.cid, self.carrier.way)
        self.show(self.carrier.searching, False)
        self.rest()
        self.carrier.start(self.core, self._linked, self._got, self._ended)

    def close(self):
        """Radio off at once. What was not confirmed goes over the network."""
        if self.core is None:
            return
        self.core = self.epoch = None
        for timer in self.timers.values():
            GLib.source_remove(timer)
        self.timers.clear()
        self.carrier.stop()
        if self.sending:
            self._finish(False)

    def _ended(self, reason):
        if self.core is not None:
            self.close()
            self.over(reason)

    def rest(self):
        self._after("ruhe", REST_S * 1000, lambda: self._ended(self.carrier.rest))

    def _after(self, name, ms, what):
        self._cancel(name)

        def due():
            self.timers.pop(name, None)
            if self.core is not None:
                what()
            return False
        self.timers[name] = GLib.timeout_add(int(ms), due)

    def _cancel(self, name):
        timer = self.timers.pop(name, None)
        if timer:
            GLib.source_remove(timer)

    @property
    def busy(self):
        return self.core is None or self.epoch is None or self.sending is not None

    def _linked(self, epoch):
        if self.core is None or epoch == self.epoch:
            return
        self.epoch = epoch
        if epoch is None:
            if self.sending:
                self._finish(False)
            self.show(NO_ANSWER + " Sucht neu …" if self.silent else "Verbindung weg. Sucht in der Nähe …", False)
        else:
            self.rest()
            self.show(self.carrier.ready, False)

    def send(self, text):
        """LiChatError: too long, not possible now."""
        from .account import LiChatError
        if self.epoch is None:
            raise LiChatError("Noch ist niemand in der Nähe verbunden")
        if self.busy:
            raise LiChatError("Einen Moment, es läuft gerade eine Übertragung")
        self.sending = {**self.account.sound_send(self.cid, text, self.core, self.epoch, self.carrier.way), "tries": 1}
        self.news([])
        self.rest()
        self._parts(range(len(self.sending["parts"])))

    def _parts(self, which):
        self.show("Wird gesendet …", True)
        for i in which:
            self.carrier.send(self.sending["parts"][i])
        self._after("antwort", self.carrier.patience([self.sending["parts"][i] for i in which]), self._silence)

    def _again(self, which):
        if self.sending["tries"] >= self.carrier.tries:
            self._finish(False)
            self.silent = True
            self.carrier.again()
            self.silent = False
            return
        self.sending["tries"] += 1
        self._parts(which)

    def _silence(self):
        if self.sending:
            self._again([len(self.sending["parts"]) - 1])        # the other side answers to any part it knows

    def abort(self):
        """„Abbrechen“ while it goes out: the network takes it."""
        if self.sending:
            self._finish(False, "Abgebrochen. Die Nachricht geht über das Netz, sobald es da ist.")

    def _finish(self, arrived, failed=NO_ANSWER):
        mid, self.sending = self.sending["mid"], None
        self._cancel("antwort")
        account, cid = self.account, self.cid
        self.run(lambda: account.sound_done(cid, mid, arrived))
        self.show("Angekommen." if arrived else failed, False)

    def _got(self, packet):
        event = self.core.empfangen(packet) if self.core is not None else None
        if event is None:                    # forged, foreign, broken
            return
        self.rest()
        kind, epoch = event[0], event[1]
        if not self.carrier.finds and kind == "nachricht":
            self.epoch = epoch
        if kind == "antwort":
            going = self.sending
            if going and (epoch, event[2]) == (going["epoch"], going["counter"]):
                again = [i for i in range(len(going["parts"])) if event[3] >> i & 1]
                if again:
                    self._again(again)
                else:
                    self._finish(True)
            return
        key = (epoch, bytes(event[2]), event[3])
        if key in self.known:                # it only missed my answer
            self._answer(key)
        elif kind == "teil":
            self._after("fehlt", 1 if event[6] else PART_MS, lambda: self._answer(key))
        else:
            self._cancel("fehlt")
            news = self.account.sound_received(self.cid, *key, bytes(event[4]), self.carrier.way)
            if news is None:                 # a recording from another day
                return
            self.known.add(key)
            self._answer(key)
            self.news(news)
            self.show("Nachricht empfangen.", self.sending is not None)

    def _answer(self, key):
        missing = 0 if key in self.known else self.core.fehlt(*key)
        packet = None if missing is None else self.core.antwort_paket(*key, missing)
        if packet is not None:
            self.carrier.send(bytes(packet))
