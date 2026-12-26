"""„Akustikkoppler“ (f0e9923d): an open „Per Ton“ window – texts of one conversation as sound, both ways, end-to-end encrypted
in the core (core/src/koppler.rs). Microphone and loudspeaker only run between open() and close().

One at a time: while this side sounds it does not listen. The parts of a message go out in one go, then the other side says
„I have it“ or which parts are missing; those sound again. The same steps as in Android's Koppler.kt.

In a group (68425a40) everybody answers in turn: all devices work out the same order, and each lets those before it go first –
a sound, or SLOT_MS of silence if that one is not listening. The sender adds up what is missing and plays it once for all. The
answers are not signed: „Bestätigung gehört“, never „Angekommen“ and no ticks."""

from gi.repository import GLib

from . import ton
from .account import LiChatError

GAP = bytes(48000 // 2 * 2)          # half a second between two parts
ANSWER_MS = 1200                     # the other's loudspeaker has to end first
PART_MS = 14000                      # the longest part and its gap: nothing by then – ask for what is missing
WAIT_MS = 10000                      # for an answer: its sound, a slow loudspeaker, a slow microphone
TRIES = 3
SLOT_MS = 1800                       # until the next one's first tones are surely heard
LATE_MS = 60000                      # whoever turns up within that time after a message still gets it
PAUSE_MS = 2500                      # nothing more sounds: the last part is over, or everybody has answered
REST_S = 120                         # nobody does anything: it closes itself


class Talk:
    """show(text, busy): what is going on. news(list): messages that came in. over(reason): it closed itself.
    run(job): does a job that talks to the server, somewhere else."""

    def __init__(self, account, cid, show, news, over, run, level=lambda _loud: None, player=None, ear=None):
        self.account, self.cid = account, cid
        self.show, self.news, self.over, self.run, self.level = show, news, over, run, level
        self.player, self.ear = player or ton.Player(), ear or ton.Listener()
        self.core = None
        self.sending = None          # {"mid", "parts", "counter", "epoch", "tries"}
        self.coming = None           # (epoch, device, counter) of a message half here
        self.known = set()
        self.incoming = False        # a sound has begun, nobody knows yet what it says
        self.playing = False
        self.timers = {}
        self.partner = None          # the epoch the other side was heard in
        self.begun = False           # „Ein Ton kommt an …“ stands there
        self.group = False
        self.present = set()         # a group: who was heard since it was opened
        self.missed = None           # my last message, while somebody has not confirmed it
        self.turn = None             # a group: whose answers I let go first {"key", "left", "count", "begun", "slot", "done"}

    # ---------------------------------------------------------------- open and close

    def open(self):
        self.core = self.account.sound_open(self.cid)
        self.group, self.turn, self.present, self.missed = len(self.account.members(self.cid)) > 2, None, set(), None
        self.ear.start(self._heard, self._ended, self.level, seconds=None, ear=self.core)
        self._idle()

    def close(self):
        """Quiet at once, microphone shut. What was not confirmed goes over the network."""
        if self.core is None:
            return
        self.core = None
        for timer in self.timers.values():
            GLib.source_remove(timer)
        self.timers.clear()
        self.player.stop()
        self.ear.stop()
        self.playing, self.coming, self.incoming, self.turn = False, None, False, None
        if self.sending:
            self._finish(False)

    def _ended(self, error):
        self.close()
        self.over(error)

    def _idle(self):
        self.rest()
        if self.sending is None and self.coming is None and not self.playing:
            self.show("Hört zu …", False)

    def rest(self):
        """Something happens – a part came in, somebody types: the two quiet minutes begin again."""
        if self.core is not None:
            self._after("ruhe", int(REST_S * 1000), lambda: self.rest() if self.busy else self._ended(
                "Zwei Minuten Ruhe – die Akustikkopplung ist wieder aus."))

    def _after(self, name, ms, what):
        self._cancel(name)

        def due():
            self.timers.pop(name, None)
            if self.core is not None:
                what()
            return False
        self.timers[name] = GLib.timeout_add(ms, due)

    def _cancel(self, name):
        timer = self.timers.pop(name, None)
        if timer:
            GLib.source_remove(timer)

    # ---------------------------------------------------------------- sending

    @property
    def busy(self):
        return self.core is None or self.playing or self.sending is not None or self.coming is not None \
            or self.incoming or self.turn is not None

    def send(self, text):
        """Only from a held button. LiChatError: too long, not possible now."""
        if self.busy:
            raise LiChatError("Einen Moment, es läuft gerade eine Übertragung")
        sound = self.account.sound_send(self.cid, text, self.core, self.partner)
        self.missed = None
        self.sending = {**sound, "tries": 1, "begun": {sound["epoch"]: sound}}
        self.news([])
        self._parts(range(len(self.sending["parts"])))

    def _parts(self, which):
        sound = GAP.join(self.sending["parts"][i] for i in which)
        seconds = max(1, round(len(sound) / 96000))
        if self.group:
            count = (self.account.sound_turn(self.cid, self.sending["epoch"]) or (0, 1))[1]
            self.show(f"Wird gesendet, etwa {seconds} Sekunden. Mit den Bestätigungen bis zu {seconds + round(count * 4.5) + 3} …", True)
            self.sending.update(left=count, count=count, answers={})
            self._play(sound, lambda: (self.show("Wartet auf die Bestätigungen …", True), self._collect()))
            return
        self.show(f"Wird gesendet, etwa {seconds} Sekunden …", True)
        self._play(sound, lambda: (self.show("Wartet auf die Bestätigung …", True), self._after("antwort", WAIT_MS, self._silence)))

    def _collect(self):
        """A group: until nobody can be about to answer any more."""
        self._after("antwort", PAUSE_MS + self.sending["left"] * SLOT_MS, self._collected)

    def _collected(self):
        going = self.sending
        if self.playing or self.incoming or self.turn or self.coming:             # somebody else talks: let them finish
            going["left"] = going["count"]
            self._collect()
            return
        done, missing = going.get("done", []), 0
        for device, lacks in going["answers"].items():
            if not set(self.account.sound_names(self.cid, going["epoch"], [device])) & set(done):
                missing |= lacks
        again = [i for i in range(len(going["parts"])) if missing >> i & 1]
        silent = self.present & set(self.account.sound_names(self.cid, going["epoch"])) - set(done)
        if again and going["tries"] < TRIES:
            going["tries"] += 1
            self._parts(again)
        elif done and silent and going["tries"] < TRIES:              # was here a moment ago and heard nothing: once more, then no longer
            self.present -= silent
            going["tries"] += 1
            self._parts(range(len(going["parts"])))
        elif done or again:
            self._finish(False)
        elif not going.pop("apart", False):
            # two began at the same moment and heard nothing of each other: each waits as many turns as its place in the list
            going["apart"] = True
            place = (self.account.sound_turn(self.cid, going["epoch"]) or (0, 1))[0]
            self._after("antwort", place * SLOT_MS, self._collected)
        else:
            self._silence()

    def _latecomer(self):
        """Somebody who has not confirmed my last message has just been heard – perhaps they sent at the same moment and were the
        quieter one. They get it once more, only once."""
        going = self.missed
        if not going or self.sending or not self.present & set(self.account.sound_names(self.cid, going["epoch"])) - set(going.get("done", [])):
            return
        if self.busy:
            self._after("nachholen", PAUSE_MS, self._latecomer)
            return
        self.missed, self.sending = None, going
        going.update(late=True, apart=True, tries=TRIES - 1)
        self._parts(range(len(going["parts"])))

    def _silence(self):
        going = self.sending
        if not going:
            return
        if going["tries"] >= TRIES + len(going["epochs"]) - 1:
            self._finish(False)
            return
        going["tries"] += 1
        # nobody answers: perhaps the other side does not know the group's last change yet – the next older epoch (68425a40)
        epochs = going["epochs"]
        epoch = epochs[(epochs.index(going["epoch"]) + 1) % len(epochs)]
        if epoch not in going["begun"]:
            try:
                going["begun"][epoch] = self.account.sound_again(self.cid, going["mid"], self.core, epoch)
                going.update(going["begun"][epoch])
                self._parts(range(len(going["parts"])))
                return
            except LiChatError:
                epochs.remove(epoch)
                epoch = going["epoch"]
        going.update({k: going["begun"][epoch][k] for k in ("parts", "counter", "epoch")})
        self._parts([len(going["parts"]) - 1])                   # the other side answers again to any part it knows

    def _finish(self, arrived):
        going, self.sending = self.sending, None
        mid, heard = going["mid"], going.get("done")
        self._cancel("antwort")
        account, cid = self.account, self.cid
        if not going.get("late"):
            self.run(lambda: account.sound_done(cid, mid, arrived))
        if self.group and self.core and not going.get("late") and set(account.sound_names(cid, going["epoch"])) - set(heard or ()):
            self.missed = going
            self._after("verpasst", LATE_MS, lambda: setattr(self, "missed", None))
        if heard:
            everybody = {*heard, account.username} >= set(account.members(cid))
            self.show(f"Bestätigung gehört: {', '.join(map(account.display, heard))}." + ("" if everybody else " Alle anderen bekommen sie über das Netz."), False)
            return
        self.show("Angekommen." if arrived else "Keine Bestätigung gehört. Die Nachricht geht über das Netz, sobald es da ist.", False)

    def _play(self, sound, then):
        self.playing = self.ear.deaf = True

        def done(error):
            self.playing = self.ear.deaf = False
            if self.core is None:
                return
            if error:
                if self.sending:
                    self._finish(False)
                self.show(error, False)
                return
            self.rest()
            then()
        self.player.play(sound, done)

    # ---------------------------------------------------------------- listening

    def _heard(self, events):
        for event in events:
            if self.core is None:
                return
            self.rest()
            kind, epoch = event[0], event[1]
            if kind == "ton":
                self._sound(event[1])
                continue
            if kind == "antwort":
                self._answered(epoch, event[2], event[3], event[4])
                continue
            key = (epoch, bytes(event[2]), event[3])
            if self.group:
                self.present.update(self.account.sound_names(self.cid, epoch, [key[1]]))
            if key in self.known:                            # it only missed my answer
                self._answer_soon(key, ANSWER_MS)
            elif kind == "teil":
                have, count, last = event[4:]
                self.coming = key
                self.show(f"Empfängt … Teil {have} von {count}", True)
                self._answer_soon(key, ANSWER_MS if last else PART_MS)
            else:
                self.coming = None
                self.known.add(key)
                news = self.account.sound_received(self.cid, *key, bytes(event[4]))
                if news is None:                             # played before, on another day: an old recording
                    self.known.discard(key)
                    self._idle()
                    continue
                self.partner = epoch                         # my answer to it in the same one
                self.show("Nachricht empfangen.", True)
                self.news(news)
                self._answer_soon(key, ANSWER_MS)

    def _sound(self, began):
        """Michelle 26.12.: the first tones already count – the microphone stays open, and nobody sends into them."""
        self.incoming = began
        if self.group and not self.playing:
            if self.sending:
                if began:
                    self._after("antwort", PART_MS, self._collected)
                else:
                    self.sending["left"] = max(0, self.sending["left"] - 1)
                    self._collect()
            if self.turn and began:
                self._after("bestaetigen", PART_MS, self._my_turn)
            elif self.turn:
                if self.turn["begun"]:
                    self.turn["left"] = max(0, self.turn["left"] - 1)
                self.turn["slot"] = False
                self._after("bestaetigen", ANSWER_MS, self._my_turn)
        elif began and self.sending and not self.playing:
            self._after("antwort", WAIT_MS, self._silence)            # that may be the answer
        if self.sending is None and self.coming is None and not self.playing and "bestaetigen" not in self.timers:
            if began:
                self.show("Ein Ton kommt an …", True)
            elif self.begun:                                          # „Angekommen.“ stays (Michelle 26.12.)
                self.show("Hört zu …", False)
            self.begun = began

    def _answer_soon(self, key, ms):
        if not self.group:
            self._after("bestaetigen", ms, lambda: self._answer(key))
            return
        turn = self.account.sound_turn(self.cid, key[0], key[1])
        if turn is None:                                              # taken out meanwhile, one of us
            self._cancel("bestaetigen")
            self.coming = self.turn = None
            self._idle()
            return
        self.turn = {"key": key, "left": turn[0], "after": turn[1] - 1 - turn[0], "begun": False, "slot": False, "done": False}
        if self.sending:
            self.sending["left"] = self.sending["count"]              # mine waits until everybody has answered this one
        self._after("bestaetigen", min(ms, PAUSE_MS), self._my_turn)

    def _my_turn(self):
        """One more has answered or stays silent: is it me?"""
        turn = self.turn
        if turn is None:
            return
        if self.playing:
            self._after("bestaetigen", ANSWER_MS, self._my_turn)
            return
        turn["begun"] = True
        if turn["slot"]:
            turn["left"] -= 1
        if turn["left"] > 0:
            turn["slot"] = True
            self._after("bestaetigen", SLOT_MS, self._my_turn)
        elif turn["done"]:
            self.turn = None
            self.show("Nachricht empfangen und bestätigt.", False)
            if self.missed:
                self._after("nachholen", (self.account.sound_turn(self.cid, self.missed["epoch"]) or (0, 1))[0] * SLOT_MS, self._latecomer)
        else:
            self._answer(turn["key"])

    def _answer(self, key):
        missing = 0 if key in self.known else self.core.fehlt(*key)
        if self.playing or (missing and self.incoming and not self.group):            # the next part has begun
            self._answer_soon(key, ANSWER_MS)
            return
        sound = None if missing is None else self.core.antwort(*key, missing)
        if sound is None:
            self.coming = self.turn = None
            self._idle()
            return

        def then():
            if self.group:
                turn = self.turn
                if turn and turn["key"] == key:
                    if not missing:                                    # nobody sends until the others have answered, too
                        turn.update(left=turn["after"], done=True, slot=False)
                        self.show("Nachricht empfangen und bestätigt.", True)
                        self._after("bestaetigen", ANSWER_MS, self._my_turn)
                        return
                    self.turn = None
            if missing:
                self.show("Teile fehlen noch. Hört weiter zu …", True)
                self._after("bestaetigen", PART_MS + (turn["after"] * 5000 if self.group and turn else 0), lambda: (setattr(self, "coming", None), self.show("Die Nachricht kam nicht vollständig an.", False)))
            else:
                self.show("Nachricht empfangen und bestätigt.", False)
        self._play(sound, then)

    def _answered(self, epoch, counter, missing, device):
        going = self.sending
        if not going or (epoch, counter) != (going["epoch"], going["counter"]) or self.playing:
            return
        self.partner = epoch
        going["epochs"] = [epoch]
        if self.group:
            going["answers"][bytes(device)] = missing
            self.present.update(self.account.sound_names(self.cid, epoch, [device]))
            if not missing:
                going["done"] = sorted({*going.get("done", []), *self.account.sound_names(self.cid, epoch, [device])})
                if going["done"] == self.account.sound_names(self.cid, epoch) and not going["left"]:          # somebody's second device may still answer
                    self._finish(False)
            return
        self._cancel("antwort")
        again = [i for i in range(len(going["parts"])) if missing >> i & 1]
        if not again:
            self._finish(True)
        elif going["tries"] < TRIES:
            going["tries"] += 1
            self._parts(again)
        else:
            self._finish(False)
