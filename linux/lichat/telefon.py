"""The one call of this computer (1ce3a760), twin of Telefon.kt: brings together who rings (anrufe.py) and the line (leitung.py). All of it
runs on one thread of its own, so nothing overtakes anything.

For the window: Telefon(show, missed) – show(Anruf or None) with every change and missed(chat, name, video), both in the main loop. Then call(),
accept(), decline(), hang_up(), away(), mute(on), camera(on), lock(on), choose_camera(id), cameras(), and heard(account, news) for everything from fetch() that has "phone". [now] is what
was shown last, [busy] whether a call is on: no update and no recording meanwhile. [mine], [view]: my picture
and theirs, two Gdk.Paintable that stay the same for all calls and are empty without a picture."""

import queue
import threading
import traceback
from dataclasses import dataclass, replace

from gi.repository import GLib

from . import anrufbild, leitung
from .account import LiChatError
from .anrufe import RING
from .status import running

NO_WAY = "Eure beiden Netze lassen keine direkte Verbindung zu."
NOT = "Der Anruf hat nicht geklappt"
LATE = "Zu spät, der Anruf ist vorbei"
DARK = "Die Kamera geht nicht, oder ein anderes Programm benutzt sie gerade"
STRANGE = "Im Gespräch ist ein neues Gerät, das noch nicht bestätigt ist"
SOUND_ONLY = "Nur Ton: Die andere Person hat noch eine ältere Version von LiChat"


class OneByOne:
    """What is handed in runs on one thread, in that order. Python waits for the threads of a ThreadPoolExecutor before it ends, also for one that waits
    for a server – LiChat was closed and its process still there (Michelle 29.12.). This one ends with LiChat."""

    def __init__(self, name):
        self.name, self.jobs, self.thread, self.over, self.lock = name, queue.SimpleQueue(), None, False, threading.Lock()

    def submit(self, what, *args):
        """→ an Event: done."""
        done = threading.Event()
        with self.lock:
            if self.over:
                raise RuntimeError("zu Ende")
            self.jobs.put((what, args, done))
            if self.thread is None:
                self.thread = threading.Thread(target=self._work, name=self.name, daemon=True)
                self.thread.start()
        return done

    def _work(self):
        while (job := self.jobs.get()) is not None:
            what, args, done = job
            try:
                what(*args)
            except Exception:  # noqa: BLE001 – the next one still has its turn
                traceback.print_exc()
            finally:
                done.set()

    def shutdown(self):
        """Nothing new, and wait for what is there."""
        with self.lock:
            self.over = True
            self.jobs.put(None)
        if self.thread is not None:
            self.thread.join()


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
    video: bool = False          # began as a video call
    can: bool = False            # both sides know pictures
    camera: bool = False         # mine is on
    theirs: bool = False         # theirs is on


class Telefon:
    PATIENCE, LOST_S = 20, 20

    def __init__(self, show, missed=lambda _chat, _name, _video: None, line=leitung.Line, off=lambda: False):
        self.show, self.missed, self.make, self.off = show, missed, line, off          # [off]: calls are switched off (930e680d)
        self.now = self._call = None
        self.thread = OneByOne("lichat-anruf")
        self.farewell = OneByOne("lichat-anruf-ende")        # telling the other side that it is over: without a network that takes a while
        self.account = self.line = self.id = None
        self.taken = self.remote = False
        self.ways, self.theirs = [], []
        self.turn = 0
        self.collecting = False
        self.told = self.wish = False          # what the other side knows about my camera, and what I want
        self.wished = False
        self.locked = self.paused = False      # the screen is locked, also between calls; my camera would be on otherwise
        self.which = self.measuring = None     # the camera
        self.pictures = leitung.possible_pictures()
        self.mine, self.view = anrufbild.Bild(), anrufbild.Bild()

    @property
    def busy(self):
        return self.now is not None and self.now.phase != "vorbei"

    # ---------------------------------------------------------------------------------------- what the person does

    def call(self, account, cid, video=False):
        def go():
            if self._call and self._call.phase != "vorbei":
                return
            self._begin(account)
            self._show(Anruf("", cid, account.display(account.phone_partner(cid) or ""), True, "ruft", "Wird angerufen …", video=video, can=self.pictures))
            self.relay = account.phone_relay()
            self._open(self.relay)
            self.line.offer(self._in_this(described))

        def described(own):
            if own is None:
                self._finish(NOT, failed=True)
                return
            try:
                self.farewell.submit(lambda: None).wait(20)          # the end of the last call first, or the new one finds them busy
                self.id = account.phone_call(cid, own, relay=self.relay, picture=video if self.pictures else None)
            except LiChatError as error:
                self._finish(str(error))
                return
            self.told = video
            self._show(replace(self._call, id=self.id))
            self._camera(video)
            self._ring(True)
            self._after(RING, lambda: self._call.phase == "ruft" and self._finish("Keine Antwort", offer=True))
        self._run(go)

    def accept(self, video=False):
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
            elif not self.account.phone_accept(self.id, own, picture=video if self.pictures else None):
                self._finish(self._why(LATE))
            else:
                self.remote, self.told = True, video
                self._connecting()
                self._camera(video)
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

    def cameras(self):
        """[(id, name)]. May take a moment."""
        return anrufbild.cameras()

    def choose_camera(self, which):
        def go():
            self.which = which
            if self.wish:
                self._camera(True)
        self._run(go)

    def camera(self, on):
        """Always answered by one show(); on only once there is a picture."""
        def go():
            self.paused = False
            if self._call:
                self._camera(on)
        self._run(go)

    def lock(self, on):
        """The screen is locked: nobody sits before it, so my camera is off until it is unlocked. The sound goes on."""
        def go():
            if on == self.locked:
                return
            self.locked = on
            if on and self.wish:
                self._camera(False)
                self.paused = True
            elif not on and self.paused:
                self.paused = False
                if self._call and self._call.phase in ("ruft", "verbindet", "spricht", "weg"):
                    self._camera(True)
        self._run(go)

    def close(self):
        """LiChat ends: hung up, and the other side knows."""
        self.hang_up()
        self.thread.shutdown()
        self.farewell.shutdown()

    # ---------------------------------------------------------------------------------------- what comes in

    def heard(self, account, news):
        self._run(lambda: self._heard(account, news))

    def _heard(self, account, news):
        what, which = news["phone"], news["id"]
        if what in ("klingelt", "kreuz"):
            call = account.phone_now()
            if not call or call["id"] != which:          # begun and over came together
                self._lost(account, news["chat"], which)
                return
            if what == "klingelt" and self.off():        # nothing rings and nothing goes back: they see „Keine Antwort“, here it is a missed call
                timer = threading.Timer(call["rest"] + 0.2, lambda: self._run(lambda: (account.phone_now(), self._lost(account, news["chat"], which))))
                timer.daemon = True
                timer.start()
                return
            if what == "kreuz":                          # both at once: mine is over, theirs goes on, and I wanted it anyway
                self._close()
            self._begin(account)
            self.id, theirs = which, account.phone_offer_picture(which)
            wished = what == "kreuz" and self.wished
            self._show(Anruf(which, call["chat"], account.display(call["with"]), False, "klingelt", "Videoanruf" if theirs else "Sprachanruf", video=bool(theirs), can=self.pictures and theirs is not None, theirs=bool(theirs)))
            if what == "kreuz":
                self.accept(wished)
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
                theirs = news.get("bild")
                self._show(replace(self._call, phase="verbindet", said="Verbindet …", can=self.pictures and theirs is not None, theirs=bool(theirs)))
                if theirs is None and self.wish:
                    self._camera(False)
                self.line.ring(False)
                self.line.take(news["sdp"], self._in_this(fits))
            elif what == "weg":
                self.theirs += news["wege"]
                self._swap()
            elif what == "bild":
                self._show(replace(self._call, theirs=news["an"]))
                if not news["an"]:
                    self.view.clear()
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
        self.wished = self.wish or self.paused          # both at once: what I wanted goes on in their call
        self._close()
        self.told = self.wish = self.paused = False
        self.turn += 1
        self.account, self.id = account, None
        self.taken = self.remote = self.collecting = False
        self.ways, self.theirs = [], []

    def _open(self, relay=None):
        def way(mid, number, text):
            self.ways.append([mid, number, text])
            if not self.collecting:
                self.collecting = True
                self._after(0.05, together)

        def together():
            self.collecting = False
            self._swap()
        self.line = self.make(self._in_this(way), self._in_this(self._stands), relay=relay, pictures=(self.mine, self.view) if self.pictures else None, light=self._in_this(self._light))

    def _connecting(self):
        """Taken: from here on both sides say where they are."""
        self.taken = True
        self._tell_camera()
        self._swap()
        self._after(self.PATIENCE, lambda: self._call.phase == "verbindet" and self._finish(NO_WAY, failed=True))

    def _swap(self):
        if self.remote and self.theirs and self.line:
            ways, self.theirs = self.theirs, []
            self.line.add(ways)
        while self.taken and self.ways and self.id:
            part, self.ways = self.ways[:20], self.ways[20:]
            if not self.account.phone_ways(self.id, part) and self.account.phone_now() is None:
                self._finish(self._why(NOT))
                return

    def _camera(self, on):
        call = self._call
        if call.phase not in ("ruft", "verbindet", "spricht", "weg") or not call.can or not self.line:
            on = False
        if on and self.locked:           # locked while the call was still being put through, or the camera gave out
            on, self.paused = False, True
        self.wish = on
        good = not self.line or self.line.camera(on, self.which)
        if not on or not good:
            self._light(False)
        else:
            self._measure()

    def _light(self, on):
        """My camera gives pictures, or none any more."""
        failed, self.wish = not on and self.wish, on and self.wish
        if failed and self.line:
            self.line.camera(False)
        self._show(replace(self._call, camera=self.wish, said=DARK if failed else "" if on and self._call.said == DARK else self._call.said))
        self._tell_camera()
        if failed:
            self._after(6, lambda: self._call.said == DARK and self._show(replace(self._call, said="Wird angerufen …" if self._call.phase == "ruft" else "")))

    def _tell_camera(self):
        if self.taken and self._call.can and self.wish == self._call.camera != self.told and self.account.phone_camera(self.id, self._call.camera):
            self.told = self._call.camera

    def _measure(self):
        turn = self.measuring = object()

        def look():
            if self.measuring is turn and self.wish and self.line:
                self.line.measure()
                self._after(2, look)
        self._after(2, look)

    def _why(self, else_):
        chat = self.account.chats.get(self._call.chat) or {}
        return STRANGE if chat.get("ungefragt") or self.account.question(self._call.chat) else else_

    def _stands(self, state):
        call = self._call
        if state == leitung.CONNECTED:
            self.account.phone_connected(call.id)
            alone = call.out and call.video and self.pictures and not call.can and not call.since
            self._show(replace(call, phase="spricht", said=SOUND_ONLY if alone else "", since=call.since or running()))
            if alone:
                self._after(8, lambda: self._call.said == SOUND_ONLY and self._show(replace(self._call, said="")))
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

    def _lost(self, account, chat, which):
        kind = account.phone_lost(chat, which)
        if kind:
            who = account.display(account.phone_partner(chat) or "")
            GLib.idle_add(lambda: self.missed(chat, who, kind == "bild") and False)

    def _missed(self):
        call = self._call
        self._close()
        self._show(None)
        GLib.idle_add(lambda: self.missed(call.chat, call.name, call.video) and False)

    def _finish(self, why, failed=False, told=True, offer=False):
        """[told]: the other side still has to learn it. The window says why, and it goes away by itself."""
        self._close()
        which, self.id = self.id, None
        if self._call:
            self._show(replace(self._call, phase="vorbei", said=why, offer=offer, camera=False, theirs=False))
        if which and told:
            self.account.phone_end(which, failed, later=self.farewell.submit)
        self._after(12 if offer or failed else 2, lambda: self._call.phase == "vorbei" and self._show(None))
