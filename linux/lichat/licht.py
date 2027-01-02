"""„Lichtkopplung“: light as a carrier of funk.py, and real Morse (9dc45951): the phone's torch blinks, a camera reads it (core/src/licht.rs).
A computer has no torch – its screen blinks instead. Nobody has to be found: the devices are pointed at each other. Camera and
light are never on at once, the own light would dazzle. Never more than three flashes a second."""

import time

from gi.repository import GLib

READY = "Richte die Kamera auf das Gerät des anderen und seine Kamera auf deinen Bildschirm."
CHARS = 40                # more would be minutes
ANSWER = 22               # bytes
ANSWER_S = 35
PAUSE_MS = 2500           # after a message the other side needs a moment to look again
LONGEST_ANSWER_MS = 56000
FLASHES = "Höchstens drei Blitze je Sekunde. Wer empfindlich auf flackerndes Licht reagiert, sollte nicht hinsehen."


def seconds(text):
    """About how long a text blinks."""
    return round(1 + ((30 + len(text.strip().encode())) * 8 + 2) // 3 * 0.574)


def words(s):
    return f"{s} Sekunden" if s < 90 else f"{round(s / 60, 1)} Minuten".replace(".", ",")


class Licht:
    """[device]: look(morse, seen, failed) · blink(times, done(error)) · dark() · stop() – Rechner below, or a test's."""
    way, tries, finds = "licht", 2, False
    searching = ready = READY
    rest = "Zehn Minuten war es still. Die Kamera ist wieder aus."

    def __init__(self, device, tell, blinking):
        self.device, self.tell, self.blinking = device, tell, blinking
        self.turn, self.queue, self.busy, self.answering, self.last, self.now = 0, [], False, False, None, None

    def start(self, core, linked, got, over):
        self.turn += 1
        self.got, self.over = got, over
        epoch = core.epoche()
        if epoch is None:
            GLib.idle_add(lambda: over("Für dieses Gespräch fehlt noch der Schlüssel") and False)
            return
        self._look()
        linked(epoch)

    def _look(self):
        self.device.look(False, self._seen, self._fail)

    def _fail(self, reason):
        over = self.over
        self.stop()
        over(reason)

    def _seen(self, event):
        if event[0] == "licht":
            self.tell("Licht erkannt, liest … Beide Geräte ruhig halten." if event[1] else READY)
        elif event[0] == "paket":
            turn, self.answering = self.turn, True
            for reading in event[1]:                  # the packet's own tag decides, the wrong ones fall through
                if turn == self.turn:
                    self.got(bytes(reading))

    def send(self, packet):
        packet = bytes(packet)
        if packet in self.queue or (self.busy and packet == self.now):
            return            # once is enough, nobody looks while it blinks
        self.queue.append(packet)
        self._next()

    def _next(self):
        from . import lichat_core
        if self.busy or not self.queue:
            return
        packet, self.busy, turn = self.queue.pop(0), True, self.turn
        self.now = packet
        self.blinking(True)
        answer = len(packet) <= ANSWER
        once = not answer and packet == self.last           # nobody has answered
        self.last = self.last if answer else packet
        times = lichat_core.blitze(packet)[:-1]       # the last darkness is the camera's turn already

        def begin():
            if turn != self.turn or not self.busy:
                return False
            self.answering = False
            ends = time.monotonic() + sum(times) / 1000 + 0.5

            def count():
                if turn != self.turn or not self.busy:
                    return False
                left = int(ends - time.monotonic() + 0.99)
                self.tell("Gleich fertig …" if left <= 0 else f"Empfangen. Bestätigt mit Licht, noch {left} s." if answer
                          else f"{'Keine Bestätigung. Blinkt noch einmal' if once else 'Blinkt'}, noch {left} s. Beide Geräte ruhig halten.")
                return left > 0
            if count():
                GLib.timeout_add(1000, count)
            self.device.blink(times, done)
            return False

        def done(error):
            if turn != self.turn:
                return
            if error:
                self._fail(error)
                return
            self.busy = False
            self._look()
            self.blinking(False)
            self.tell(READY if answer else "Wartet auf die Bestätigung, bis zu einer Minute …" if once
                      else "Wartet bis zu einer Minute auf die Bestätigung. Kommt keine, blinkt es noch einmal.")
            self._next()
        GLib.timeout_add(PAUSE_MS if answer or self.answering else 1, begin)

    def abort(self):
        """„Abbrechen“: dark at once."""
        self.queue.clear()
        if not self.busy:
            return
        self.turn += 1
        self.busy = False
        self.device.dark()
        self._look()
        self.blinking(False)

    def patience(self, packets):
        from . import lichat_core
        return sum(sum(lichat_core.blitze(p)) for p in packets) + 3000 + PAUSE_MS + LONGEST_ANSWER_MS

    def again(self):
        """Nothing to look for again: they are still pointed at each other."""

    def stop(self):
        self.turn += 1
        self.queue.clear()
        self.busy = False
        self.device.stop()


def worth(text):
    """Enough for a bubble: a word of two signs that could be read. Less is shown in the bar only."""
    return any(len(word.replace("□", "")) > 1 for word in text.split())


class Mitschrift:
    """Morse that comes in, sign by sign, as one bubble that grows. write(text, mid or None, last) → mid; [ready], [reads]: what to show."""

    def __init__(self, write, news, ready, reads):
        self.write, self.news, self.ready, self.reads = write, news, ready, reads
        self.mid, self.read = None, ""

    def seen(self, event):
        """→ what to show, or None."""
        what, value = event
        if what == "licht":
            self.done()
            return self.reads if value else self.ready
        self.read += value
        text = self.read.strip()
        if not self.mid and not worth(text):
            return f"Liest: {text}" if text else None
        fresh = self.mid is None
        self.mid = self.write(text, self.mid, fresh)
        self.news()
        return self.reads if fresh else None

    def done(self):
        if self.mid:
            self.write(self.read.strip().rstrip("□ "), self.mid, True)          # nothing readable at the very end: no sign any more
        self.mid, self.read = None, ""


class Morsen:
    """Real Morse in a conversation (Olaf 26.12.), readable by everybody. [device] as above, or ton.MorseTon: a beeping tone. show(text): what is going on;
    news(): the transcript has changed; blinking(on); over(reason): it ended by itself. Nothing goes over the network."""
    READY, HEARS = "Richte die Kamera auf das blinkende Licht.", "Hört zu …"
    CHARS = 80
    REST_S = 600

    def __init__(self, account, cid, device, show, news, blinking, over):
        self.account, self.cid, self.device = account, cid, device
        self.show, self.news, self.blinking, self.over = show, news, blinking, over
        self.core = None             # not None: open, as in funk.Talk
        self.tone = getattr(device, "tone", False)
        self.ready = self.HEARS if self.tone else self.READY
        self.page = Mitschrift(lambda text, mid, last: account.morse_note(cid, text, False, mid, save=last), news, self.ready,
                               "Morsezeichen erkannt, liest …" if self.tone else "Licht erkannt, liest …")
        self.turn, self.sending, self.quiet = 0, None, 0

    def times(self, text):
        from . import lichat_core
        return (lichat_core.morse_zeiten if self.tone else lichat_core.morse)(text)

    def seconds(self, text):
        """About how long it takes, 0: nothing in it that Morse knows."""
        times = self.times(text)
        return max(1, round(sum(times) / 1000)) if times else 0

    def open(self):
        self.core = True
        self._look()

    def rest(self):
        """Something is going on: the ten minutes begin anew."""
        if self.quiet:
            GLib.source_remove(self.quiet)
            self.quiet = 0

        def enough():
            self.quiet = 0
            self._fail("Zehn Minuten war es still. Das Mikrofon ist wieder aus." if self.tone else Licht.rest)
            return False
        if self.core:
            self.quiet = GLib.timeout_add_seconds(self.REST_S, enough)

    def _look(self):
        self.rest()
        self.show(self.ready)
        self.device.look(True, self._seen, self._fail)

    def _fail(self, reason):
        self.close()
        self.over(reason)

    def _seen(self, event):
        self.rest()
        said = self.page.seen(event)
        if said is not None:
            self.show(said)

    def send(self, text):
        times = self.times(text)
        if self.sending or not times:
            return
        self.page.done()
        self.turn += 1
        turn, ends = self.turn, time.monotonic() + sum(times) / 1000 + 0.5
        self.sending = self.account.morse_note(self.cid, text, True)
        self.blinking(True)
        self.news()

        def count():
            if turn != self.turn or not self.sending:
                return False
            left = int(ends - time.monotonic() + 0.99)
            self.show(f"Morst, noch {left} s." if left > 0 else "Gleich fertig …")
            return left > 0
        if count():
            GLib.timeout_add(1000, count)

        def done(error):
            if turn != self.turn:
                return
            if error:
                self._broken()
                self._fail(error)
                return
            self.sending = None
            self.blinking(False)
            self._look()
        self.device.blink(times, done)

    def _broken(self):
        self.turn += 1
        mid, self.sending = self.sending, None
        if mid:
            self.account.morse_broken(self.cid, mid)
            self.blinking(False)
            self.news()

    def abort(self):
        if self.sending:
            self.device.dark()
            self._broken()
            self._look()

    def close(self):
        if self.core is None:
            return
        self.core = None
        self.rest()
        self.device.stop()
        self.page.done()
        self._broken()


class Rechner:
    """The computer's camera and screen. Pictures are gone after a moment, only what blinks in them is handed on.
    show(texture) every few pictures, for aiming; [surface](light or None): the screen light, dark, or no longer blinking."""
    SOURCE = 'v4l2src extra-controls="c,exposure_dynamic_framerate=0"'          # thirty pictures also in the dark
    DRAWN_MS = 100
    AFTER_MS = 1300

    def __init__(self, show, surface, source=None):
        self.show, self.surface, self.source = show, surface, source or self.SOURCE
        self.turn, self.pipeline, self.timer, self.closing = 0, None, 0, 0

    def look(self, morse, seen, failed):
        import gi
        gi.require_version("Gst", "1.0")
        from gi.repository import Gdk, Gst
        from . import lichat_core
        self._halt()
        if not self.closing:
            self.surface(None)
        turn, eye, count = self.turn, lichat_core.Auge(morse), [0]
        Gst.init(None)
        w, h = 640, 480

        def problem():
            if turn == self.turn:
                self.stop()
                failed("Keine Kamera gefunden, oder ein anderes Programm benutzt sie gerade")
            return False
        try:
            pipeline = self.pipeline = Gst.parse_launch(f"{self.source} ! videoconvert ! videoscale ! video/x-raw,format=GRAY8,width={w},height={h} "
                                                        "! appsink name=auge emit-signals=true sync=false max-buffers=2 drop=true")
        except GLib.Error:
            GLib.idle_add(problem)
            return

        def picture(sink):
            sample = sink.emit("pull-sample")
            buffer = sample.get_buffer()
            data = buffer.extract_dup(0, buffer.get_size())
            stride = len(data) // h
            found = eye.bild(buffer.pts // 1_000_000, data, stride, w, h)
            count[0] += 1
            frame = data if count[0] % 3 == 1 else None

            def here():
                if turn == self.turn:
                    if frame:
                        self.show(Gdk.MemoryTexture.new(w, h, Gdk.MemoryFormat.G8, GLib.Bytes.new(frame), stride))
                    for event in found:
                        if turn == self.turn:
                            seen(event)
                return False
            if frame or found:
                GLib.idle_add(here)
            return Gst.FlowReturn.OK
        pipeline.get_by_name("auge").connect("new-sample", picture)
        bus = pipeline.get_bus()
        bus.add_signal_watch()
        bus.connect("message::error", lambda *_: problem())
        if pipeline.set_state(Gst.State.PLAYING) == Gst.StateChangeReturn.FAILURE:
            GLib.idle_add(problem)

    def _blind(self):
        pipeline, self.pipeline = self.pipeline, None
        if pipeline:
            from gi.repository import Gst
            pipeline.get_bus().remove_signal_watch()
            pipeline.set_state(Gst.State.NULL)

    def blink(self, times, done):
        self.dark()
        turn, state = self.turn, {"i": 0, "due": time.monotonic() + 0.6, "last": 0.0}
        self.surface(False)

        def drawn():
            self.timer = 0
            done(None)
            return False

        def step():
            self.timer = 0
            if turn != self.turn:
                return False
            i = state["i"]
            if i == len(times):
                if i % 2:            # The last flash: a bright window right behind it would be one that never ends (26.12.). The camera may look already.
                    self.surface(False)
                    self.closing = GLib.timeout_add(self.AFTER_MS, self._closed)
                else:
                    self.surface(None)
                # Opening the camera holds this thread up: first let the darkness be drawn, or the last flash is too long (26.12.).
                self.timer = GLib.timeout_add(self.DRAWN_MS, drawn)
                return False
            now = time.monotonic()
            # never sooner than a third of a second after the flash before, even if that one came late
            earliest = max(state["due"], state["last"] + 0.336) if i % 2 == 0 else state["due"]
            if now >= earliest - 0.0005:
                self.surface(i % 2 == 0)
                if i % 2 == 0:
                    state["last"] = now
                state["due"], state["i"] = earliest + times[i] / 1000, i + 1
                earliest = state["due"]
            self.timer = GLib.timeout_add(max(0, int((earliest - time.monotonic()) * 1000)), step, priority=GLib.PRIORITY_HIGH)
            return False
        step()

    def _closed(self):
        self.closing = 0
        self.surface(None)
        return False

    def _halt(self):
        self.turn += 1
        if self.timer:
            GLib.source_remove(self.timer)
            self.timer = 0
        self._blind()

    def dark(self):
        self._halt()
        if self.closing:
            GLib.source_remove(self.closing)
            self.closing = 0
        self.surface(None)

    def stop(self):
        self.dark()
