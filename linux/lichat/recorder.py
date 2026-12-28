"""Voice messages on Ubuntu (f0-05/f0-12, like Messages on the Mac): the microphone through GStreamer into an M4A, its
level every 100 ms for the wave – the same ~50 bars 0…31 as on Android (1a682a79). Nothing leaves the computer here;
the recording lies in a private file (klartext.py) until it is sent or thrown away."""

import math
import os
import time
from pathlib import Path

import gi

gi.require_version("Gst", "1.0")
from gi.repository import GLib, Gst  # noqa: E402

from . import klartext  # noqa: E402

WAVE_BARS = 50
SOURCE = os.environ.get("LICHAT_MIKROFON", "pulsesrc")      # tests: "audiotestsrc is-live=true wave=sine"


def wave(raw):
    """Raw levels (0…32767) → WAVE_BARS bars 0…31: the loudest of each slice, on a square-root scale like the ear."""
    if not raw:
        return []
    slices = []
    for k in range(WAVE_BARS):
        start = k * len(raw) // WAVE_BARS
        end = max(start + 1, (k + 1) * len(raw) // WAVE_BARS)
        part = raw[min(start, len(raw) - 1):min(end, len(raw))]
        slices.append(max(part) if part else 0)
    top = max(max(slices), 1)
    return [min(31, max(1, int(31 * math.sqrt(s / top)))) for s in slices]


LEVEL = "level interval=100000000 post-messages=true"
TOO_LOUD = "Zu laut, der Ton verzerrt. Sprich leiser oder stell das Mikrofon in den Einstellungen leiser."


def peak(message):
    """What the element of LEVEL says: the loudest of the last 100 ms, 0…1, or None when the message is none of it."""
    structure = message.get_structure()
    if structure is None or structure.get_name() != "level":
        return None
    peaks = structure.get_value("peak")          # dB, 0 = loudest
    return min(1.0, 10 ** (max(peaks) / 20)) if peaks else None


class Overload:
    """Is the microphone at its limit? Once is a clap; three times within three seconds is a gain that is too high (many laptops, Michelle 28.12.).
    What is cut off there cannot be mended later, so it is said while one can still do something. LiChat never changes the system's level."""
    LIMIT, TIMES, WITHIN = 0.988, 3, 30          # −0.1 dB; of the last 30 × 100 ms

    def __init__(self):
        self.last, self.found = [], False

    def heard(self, loud):
        self.last = [*self.last[1 - self.WITHIN:], loud >= self.LIMIT]
        self.found = self.found or sum(self.last) >= self.TIMES


class Recorder:
    """start() → the microphone runs; stop() → (bytes, seconds, bars) once the file is closed, or None."""

    def __init__(self):
        Gst.init(None)
        self.pipeline = None
        self.levels = []
        self.started = 0.0
        self.before = 0.0            # seconds up to the last pause
        self.paused = False
        self.file = None
        self.overload = Overload()

    @property
    def running(self):
        return self.pipeline is not None

    def start(self):
        if self.pipeline is not None:
            return False
        try:
            fd, name = klartext.file(".m4a")      # 0600, only for me
        except klartext.NoRoom:
            return False
        os.close(fd)
        self.file = Path(name)
        self.levels, self.overload = [], Overload()
        try:
            self.pipeline = Gst.parse_launch(
                f"{SOURCE} ! audioconvert ! audioresample ! audio/x-raw,channels=1,rate=44100 "
                f"! {LEVEL} ! voaacenc bitrate=64000 ! mp4mux "
                f"! filesink location=\"{self.file}\"")
        except GLib.Error:
            self.pipeline = None
            self.file.unlink(missing_ok=True)
            return False
        bus = self.pipeline.get_bus()
        bus.add_signal_watch()
        bus.connect("message::element", self.measured)
        if self.pipeline.set_state(Gst.State.PLAYING) == Gst.StateChangeReturn.FAILURE:
            self.pipeline.set_state(Gst.State.NULL)
            self.pipeline = None
            self.file.unlink(missing_ok=True)
            return False
        self.started, self.before, self.paused = time.monotonic(), 0.0, False
        return True

    @property
    def seconds(self):
        if self.pipeline is None:
            return 0.0
        return self.before + (0.0 if self.paused else time.monotonic() - self.started)

    def pause(self):
        """The microphone rests; the pipeline's own time stands still with it, so there is no gap in the file."""
        if self.pipeline is not None and not self.paused:
            self.before, self.paused = self.seconds, True
            self.pipeline.set_state(Gst.State.PAUSED)

    def resume(self):
        if self.pipeline is not None and self.paused:
            self.started, self.paused = time.monotonic(), False
            self.pipeline.set_state(Gst.State.PLAYING)

    def measured(self, _bus, message):
        loud = peak(message)
        if loud is not None:
            self.levels.append(int(32767 * loud))
            self.overload.heard(loud)

    def stop(self, keep=True):
        """Ends the recording. keep: (bytes, seconds, bars) – None when thrown away, broken or shorter than half a second."""
        seconds = self.seconds
        pipeline, self.pipeline = self.pipeline, None
        if pipeline is None:
            return None
        if keep:
            if self.paused:
                pipeline.set_state(Gst.State.PLAYING)          # a resting pipeline would never reach the end
            pipeline.send_event(Gst.Event.new_eos())            # mp4mux writes its index only at the end
            pipeline.get_bus().timed_pop_filtered(5 * Gst.SECOND, Gst.MessageType.EOS | Gst.MessageType.ERROR)
        pipeline.set_state(Gst.State.NULL)
        pipeline.get_bus().remove_signal_watch()
        try:
            data = self.file.read_bytes() if keep and seconds >= 0.5 else b""
        finally:
            self.file.unlink(missing_ok=True)
        bars = wave(self.levels)
        self.levels = []
        return (data, round(seconds, 1), bars) if data else None
