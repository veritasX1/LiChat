"""After a break (16be33a8): the twin of Aufholen.kt.

Before the first packet in a conversation the server is asked once whether this device has every change of the group. What the person does takes them over
first. What goes out by itself only asks, and waits until they have come by mail – for a week.
"""

import contextlib
import threading
import time

from .account import LiChatError, refused

BREAK_S = 75                     # as FRESH_S: one waiting fetch (50 s) and some air
ELSEWHERE_S = 3                  # that long another server may take, all changes together
UNSURE_S = 60                    # its list could not be asked: not again before
AGAIN_S = 600                    # something was missing: not asked again before, as long as nothing came
WEEK_S = 7 * 86400
# What goes out after a fetch and nobody waits for. Anything else is something a person did.
BY_ITSELF = frozenset(("quittung", "profile", "name", "geraete", "adressen", "verschwinden_kann", "status_gesehen", "nochmal"))
# Delivery keys neither wait nor are held up by changes: what I am missing may be waiting for my key at the other end, and with somebody new in the
# group whose key has not come either, nobody could write any more. They go out as things are here, and once more when nothing is missing.
KEYS = frozenset(("zustellung", "schluessel"))
ALL, MISSING, UNSURE = "alles", "fehlt", "unklar"


class NotYet(LiChatError):
    """It goes out by itself and can wait: changes of the group are still on their way to me. Stays owed."""

    def __init__(self):
        super().__init__("Die Gruppe wird gerade geändert. Versuch es gleich noch einmal")


class Behind:
    def __init__(self, account):
        self.account = account
        self.guard = threading.Lock()          # never held while something is asked or the profile's lock is taken
        self.round = 0                         # one more with every break
        self.seen = None                       # when the mailbox was last emptied; None: not since the start
        self.looked = {}                       # chat → the round in which nothing was missing any more
        self.later = {}                        # chat → its list could not be asked: not again before
        self.missing = {}                      # chat → (the epoch in which something was missing, when I asked)
        self.told = {}                         # (chat, kind) → the epoch in which others got my delivery key while something was missing
        self.itself = threading.local()

    @staticmethod
    def _now():
        # monotonic stands still while the computer sleeps, and that is the usual break. macOS has no BOOTTIME (the tests of the Android app run
        # there), and its monotonic goes on.
        return time.clock_gettime(getattr(time, "CLOCK_BOOTTIME", time.CLOCK_MONOTONIC))

    def _busy(self):
        """In the middle of a change or of the mailbox: nobody is asked from there."""
        return self.account.lock.thread._is_owned()

    def fetched(self):
        """The mailbox has just been emptied."""
        with self.guard:
            if self._stale():
                self.round += 1
            self.seen = self._now()

    def away(self):
        with self.guard:
            self.seen = None

    def _stale(self):
        return self.seen is None or self._now() - self.seen > BREAK_S

    def stale(self):
        with self.guard:
            return self._stale()

    def begun(self, cid):
        """Begun by me just now: nothing can be missing."""
        with self.guard:
            self.looked[cid] = self.round

    def _settled(self, cid):
        return self.looked.get(cid) == self.round or self.later.get(cid, 0) > self._now()

    def known(self, cid):
        """For what is worth nothing later: never asks."""
        with self.guard:
            return not self._stale() and self._settled(cid)

    @contextlib.contextmanager
    def by_itself(self):
        """Everything written in here goes out by itself."""
        before, self.itself.on = getattr(self.itself, "on", False), True
        try:
            yield
        finally:
            self.itself.on = before

    def before(self, cid, kind):
        """Before a packet of this kind is encrypted. Raises NotYet, or when my own server is out of reach."""
        on = getattr(self.itself, "on", False)
        if on and kind in KEYS:
            self.may_tell(cid)
        elif on and kind in BY_ITSELF:
            if not self.may_tell(cid):
                raise NotYet()
        else:
            self.ready(cid)

    def key_told(self, cid, kind):
        """Whether it was told in this epoch, although something is missing: not with every fetch."""
        turn = None if self.known(cid) else self._turn(cid)
        return turn is not None and self.told.get((cid, kind)) == turn[1]

    def tell_key(self, cid, kind):
        """After it went out → whether that was for good."""
        if self.known(cid):
            self.told.pop((cid, kind), None)
            return True
        turn = self._turn(cid)
        if turn is not None:
            self.told[cid, kind] = turn[1]
        return False

    def ready(self, cid):
        """The person does something: what is missing is taken over first."""
        self._look(cid, True)

    def may_tell(self, cid):
        """It goes out by itself: may it now? My devices' own group never waits, nobody else writes in it."""
        if self.stale():
            return False                       # with the next fetch
        return self._look(cid, bool(self.account.chats.get(cid, {}).get("intern")))

    # ------------------------------------------------------------------------------------------

    def _turn(self, cid):
        with self.account.lock:
            if cid not in self.account.chats or cid not in self.account._groups():
                return None
            return self.account.device.turn(bytes.fromhex(cid))

    def _look(self, cid, take):
        if self._busy():
            return True                        # inside a change of the group: that asks for itself
        with self.guard:
            if self._settled(cid):
                return True
        turn = self._turn(cid)
        if turn is None:
            return True
        with self.guard:
            epoch, asked = self.missing.get(cid, (None, 0))
        if not take and epoch == turn[1] and self._now() - asked < AGAIN_S and not self._overdue(cid, epoch):
            return False
        if not self.account._is_far(cid):
            return self._work(cid, take) != MISSING
        answer = []

        def work():
            try:
                answer.append((self._work(cid, take), None))
            except Exception as error:
                answer.append((None, error))
        thread = threading.Thread(target=work, daemon=True, name="LiChat-Aufholen")
        thread.start()
        thread.join(ELSEWHERE_S)
        if not answer:
            self._unsure(cid)                  # it goes on beside this and may still find everything
            return True
        found, error = answer[0]
        if error is not None:
            raise error
        return found != MISSING

    def _ask(self, cid, turn):
        listing, epoch, access, _ = turn
        return self.account._order(cid, listing, {"epoche": epoch, "zugang": bytes(access).hex()}, again=True).get("aenderung")

    def _work(self, cid, take):
        with self.guard:
            now = self.round
        for _ in range(1000):
            turn = self._turn(cid)
            if turn is None:
                return ALL
            try:
                change = self._ask(cid, turn)
            except LiChatError as error:
                if refused(error) or self.account._is_far(cid):
                    return self._unsure(cid)
                raise
            if not change:
                return self._all(cid, now)
            if not take and not self._overdue(cid, turn[1]):
                with self.guard:
                    self.missing[cid] = turn[1], self._now()
                return MISSING
            take = True
            if not self._take(cid, turn[1], change):
                return self._unsure(cid)
        return self._unsure(cid)

    def _take(self, cid, epoch, change):
        from .account import unb64
        account = self.account
        with account.lock:
            turn = self._turn(cid)
            if turn is None or turn[1] != epoch:
                return True                    # it came by mail meanwhile
            try:
                return account._take_change(cid, unb64(change))
            finally:
                account.save()                 # also when only the list of devices is still to come

    def _all(self, cid, now):
        with self.guard:
            self.looked[cid] = now
            self.missing.pop(cid, None)
            self.later.pop(cid, None)
        with self.account.lock:
            chat = self.account.chats.get(cid)
            if chat and chat.pop("wechsel_fehlen", None):
                self.account.save()
        return ALL

    def _unsure(self, cid):
        """Another server out of reach, or a list nobody knows: as it was before 1.1, and not asked with every packet."""
        with self.guard:
            self.later[cid] = self._now() + UNSURE_S
        return UNSURE

    def _overdue(self, cid, epoch):
        """Something has been missing for a week in this epoch: it will not come by mail any more. The server keeps it for thirty days."""
        with self.account.lock:
            chat = self.account.chats.get(cid)
            if chat is None:
                return False
            since = chat.get("wechsel_fehlen") or {}
            if since.get("epoche") != epoch:
                chat["wechsel_fehlen"] = {"epoche": epoch, "seit": int(time.time())}
                self.account.save()
                return False
            return time.time() - since["seit"] > WEEK_S
