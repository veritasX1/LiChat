"""The one call of this computer (1ce3a760), twin of Telefon.kt: brings together who rings (anrufe.py) and the line (leitung.py). All of it
runs on one thread of its own, so nothing overtakes anything.

For the window: Telefon(show, missed) – show(Anruf or None) with every change and missed(chat, name), both in the main loop. Then call(),
accept(), decline(), hang_up(), away(), mute(on), and heard(account, news) for everything from fetch() that has "phone". [now] is what
was shown last, [busy] whether a call is on: no update and no recording meanwhile."""

import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace

from gi.repository import GLib

from . import leitung
from .account import LiChatError
from .anrufe import RING
from .status import running

NO_WAY = "Eure beiden Netze lassen keine direkte Verbindung zu."
NOT = "Der Anruf hat nicht geklappt"
LATE = "Zu spät, der Anruf ist vorbei"
STRANGE = "Im Gespräch ist ein neues Gerät, das noch nicht bestätigt ist"


@dataclass(frozen=True)
class Anruf:
    """[phase]: ruft | klingelt | verbindet | spricht | weg (for a moment nothing arrives) | vorbei. [since]: status.running() when we first
    heard each other. [offer]: nobody answered – offer a voice message or a line."""
    id: str
    chat: str
    name: str
    out: bool
    phase: str
    said: str = ""
    muted: bool = False
    since: float = 0
    offer: bool = False


class Telefon:
    PATIENCE, LOST_S = 20, 20

    def __init__(self, show, missed=lambda _chat, _name: None, line=leitung.Line):
        self.show, self.missed, self.make = show, missed, line
        self.now = self._call = None
        self.thread = ThreadPoolExecutor(1, "lichat-anruf")
        self.account = self.line = self.id = None
        self.taken = self.remote = False
        self.mine, self.theirs = [], []
        self.turn = 0
        self.collecting = False

    @property
    def busy(self):
        return self.now is not None and self.now.phase != "vorbei"

    # ---------------------------------------------------------------------------------------- what the person does

    def call(self, account, cid):
        def go():
            if self._call and self._call.phase != "vorbei":
                return
            self._begin(account)
            self._show(Anruf("", cid, account.display(account.phone_partner(cid) or ""), True, "ruft", "Wird angerufen …"))
            self.relay = account.phone_relay()
            self._open(self.relay)
            self.line.offer(self._in_this(described))

        def described(own):
            if own is None:
                self._finish(NOT, failed=True)
                return
            try:
                self.id = account.phone_call(cid, own, relay=self.relay)
            except LiChatError as error:
                self._finish(str(error))
                return
            self._show(replace(self._call, id=self.id))
            self._ring(True)
            self._after(RING, lambda: self._call.phase == "ruft" and self._finish("Keine Antwort", offer=True))
        self._run(go)

    def accept(self):
        def go():
            call = self._call
            if not call or call.phase != "klingelt":
                return
            theirs = self.account.phone_offer(call.id)
            if theirs is None:
                self._finish(LATE)
                return
            self._show(replace(call, phase="verbindet", said="Verbindet …"))
            self._open(self.account.phone_offer_relay(call.id))
            self.line.answer(theirs, self._in_this(described))

        def described(own):
            if own is None:
                self._finish(NOT, failed=True)
            elif not self.account.phone_accept(self.id, own):
                self._finish(self._why(LATE))
            else:
                self.remote = True
                self._connecting()
        self._run(go)

    def decline(self):
        def go():
            call = self._call
            if call and call.phase == "klingelt":
                self._close()
                self._show(None)
                self.account.phone_decline(call.id)
        self._run(go)

    def hang_up(self):
        def go():
            call = self._call
            if not call:
                return
            if call.phase == "klingelt":
                self.decline()
            elif call.phase == "vorbei":
                self._show(None)
            else:
                self._finish("Abgebrochen" if call.phase == "ruft" else "Aufgelegt")
        self._run(go)

    def away(self):
        self._run(lambda: self._call and self._call.phase == "vorbei" and self._show(None))

    def mute(self, on):
        def go():
            if self._call:
                self._show(replace(self._call, muted=on))
                self._hear()
        self._run(go)

    def close(self):
        """LiChat ends: hung up, and the other side knows."""
        self.hang_up()
        self.thread.shutdown(wait=True)

    # ---------------------------------------------------------------------------------------- what comes in

    def heard(self, account, news):
        self._run(lambda: self._heard(account, news))

    def _heard(self, account, news):
        what, which = news["phone"], news["id"]
        if what in ("klingelt", "kreuz"):
            call = account.phone_now()
            if not call or call["id"] != which:          # begun and over may have come together
                return
            if what == "kreuz":                          # both at once: mine is over, theirs goes on, and I wanted it anyway
                self._close()
            self._begin(account)
            self.id = which
            self._show(Anruf(which, call["chat"], account.display(call["with"]), False, "klingelt", "Sprachanruf"))
            if what == "kreuz":
                self.accept()
                return

            def vain():
                if self._call.phase == "klingelt":
                    self._missed()
                    account.phone_now()
            self._after(call["rest"] + 0.2, vain)
        elif which == self.id and self._call and self._call.phase != "vorbei":
            if what == "an":
                def fits(good):
                    if not good:
                        self._finish(NOT, failed=True)
                        return
                    self.remote = True
                    self._connecting()
                self._show(replace(self._call, phase="verbindet", said="Verbindet …"))
                self.line.ring(False)
                self.line.take(news["sdp"], self._in_this(fits))
            elif what == "weg":
                self.theirs += news["wege"]
                self._swap()
            elif what in ("ab", "besetzt"):
                self._finish("Abgelehnt" if what == "ab" else "Besetzt", told=False, offer=True)
            elif what == "ende":
                if self._call.phase == "klingelt":
                    self._missed()
                else:
                    self._finish("Aufgelegt", told=False)
            elif what == "woanders":
                self._close()
                self._show(None)

    # ---------------------------------------------------------------------------------------- inside

    def _run(self, what):
        def safely():
            try:
                what()
            except Exception as error:          # noqa: BLE001 – a call that hangs for ever would be worse
                print("LiChat, Anruf:", type(error).__name__, error)
                if self._call and self._call.phase != "vorbei":
                    self._finish(str(error) if isinstance(error, OSError) and str(error).startswith("Zum Telefonieren") else NOT, failed=True)
        try:
            self.thread.submit(safely)
        except RuntimeError:          # LiChat is ending
            pass

    def _in_this(self, what):
        """Back on the thread, and only if it is still the same call."""
        turn = self.turn
        return lambda *with_: self._run(lambda: turn == self.turn and self._call and self._call.phase != "vorbei" and what(*with_))

    def _after(self, seconds, what):
        turn = self.turn
        timer = threading.Timer(seconds, lambda: self._run(lambda: turn == self.turn and self._call and what()))
        timer.daemon = True
        timer.start()

    def _show(self, call):
        self._call = call

        def show():
            self.now = call
            self.show(call)
            return False
        GLib.idle_add(show)

    def _begin(self, account):
        self._close()
        self.turn += 1
        self.account, self.id = account, None
        self.taken = self.remote = self.collecting = False
        self.mine, self.theirs = [], []

    def _open(self, relay=None):
        def way(mid, number, text):
            self.mine.append([mid, number, text])
            if not self.collecting:
                self.collecting = True
                self._after(0.05, together)

        def together():
            self.collecting = False
            self._swap()
        self.line = self.make(self._in_this(way), self._in_this(self._stands), **({"relay": relay} if relay else {}))

    def _connecting(self):
        """Taken: from here on both sides say where they are."""
        self.taken = True
        self._swap()
        self._after(self.PATIENCE, lambda: self._call.phase == "verbindet" and self._finish(NO_WAY, failed=True))

    def _swap(self):
        if self.remote and self.theirs and self.line:
            ways, self.theirs = self.theirs, []
            self.line.add(ways)
        while self.taken and self.mine and self.id:
            part, self.mine = self.mine[:20], self.mine[20:]
            if not self.account.phone_ways(self.id, part) and self.account.phone_now() is None:
                self._finish(self._why(NOT))
                return

    def _why(self, else_):
        chat = self.account.chats.get(self._call.chat) or {}
        return STRANGE if chat.get("ungefragt") or self.account.question(self._call.chat) else else_

    def _stands(self, state):
        call = self._call
        if state == leitung.CONNECTED:
            self.account.phone_connected(call.id)
            self._show(replace(call, phase="spricht", said="", since=call.since or running()))
            self._hear()
        elif state == leitung.LOST:
            if call.phase == "spricht":
                self._show(replace(call, phase="weg", said="Verbindung unterbrochen …"))
                self._after(self.LOST_S, lambda: self._call.phase == "weg" and self._finish("Verbindung verloren", failed=True))
        else:
            self._finish("Verbindung verloren" if call.since else NO_WAY, failed=True)

    def _ring(self, on):
        """One second „tuut“, four seconds nothing."""
        if self._call.phase == "ruft" and self.line:
            self.line.ring(on)
            self._after(1 if on else 4, lambda: self._ring(not on))

    def _hear(self):
        if self.line and self._call:
            self.line.sound(not self._call.muted, True)

    def _close(self):
        line, self.line = self.line, None
        if line:
            line.close()

    def _missed(self):
        call = self._call
        self._close()
        self._show(None)
        GLib.idle_add(lambda: self.missed(call.chat, call.name) and False)

    def _finish(self, why, failed=False, told=True, offer=False):
        """[told]: the other side still has to learn it. The window says why, and it goes away by itself."""
        self._close()
        which, self.id = self.id, None
        if self._call:
            self._show(replace(self._call, phase="vorbei", said=why, offer=offer))          # at once: telling the other side may take a while
        if which and told:
            self.account.phone_end(which, failed)
        self._after(12 if offer or failed else 2, lambda: self._call.phase == "vorbei" and self._show(None))
