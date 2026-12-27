"""Pairing by sound (327fac86): playing a link and listening for one, through GStreamer. The sound itself is made and heard in
the core (core/src/ton.rs, ggwave). The microphone's samples only run through – nothing is written anywhere, and it is open
only while a Listener runs: until a link, the end of its minute or stop()."""

import os
import re
import subprocess
from array import array

import gi

gi.require_version("Gst", "1.0")
from gi.repository import GLib, Gst  # noqa: E402

try:
    from . import lichat_core
except ImportError:
    import lichat_core

CAPS = "audio/x-raw,format=S16LE,rate=48000,channels=1,layout=interleaved"
# named, not looked for: see player.py
SOURCE = os.environ.get("LICHAT_MIKROFON", "pulsesrc")
SINK = os.environ.get("LICHAT_LAUTSPRECHER", "pulsesink")
LISTEN_S = 60
QUIET = bytes(48000 // 5 * 2)          # a loudspeaker that wakes up swallows the first moment


MUTED = "Der Ton für LiChat ist stumm. Schalte ihn in den Klangeinstellungen ein und versuch es noch einmal."
ALL_MUTED = "Der Lautsprecher ist stumm oder auf 0. Stell ihn lauter und versuch es noch einmal."


def named(pipeline):
    """LiChat's own name in the sound settings. Without one it is „python3“ like every other script, and whoever once muted
    one of those has muted LiChat too (Olaf 26.12.)."""
    def added(_pipeline, _bin, element):
        if element.find_property("stream-properties"):
            element.set_property("stream-properties", Gst.Structure.new_from_string(
                "props,application.name=(string)LiChat,application.id=(string)io.github.veritasx1.LiChat,"
                "application.icon_name=(string)io.github.veritasx1.LiChat"))
        if element.find_property("client-name"):
            element.set_property("client-name", "LiChat")
    pipeline.connect("deep-element-added", added)


def silenced(pipeline):
    """Why nobody hears what is playing, or None – also when it cannot be told."""
    found = pipeline.iterate_recurse()
    while True:
        state, element = found.next()
        if state != Gst.IteratorResult.OK:
            break
        if element.find_property("mute") and element.find_property("volume") and element.find_property("stream-properties"):
            if element.get_property("mute") or element.get_property("volume") < 0.01:
                return MUTED
            try:
                said = subprocess.run(["wpctl", "get-volume", "@DEFAULT_AUDIO_SINK@"], capture_output=True, text=True, timeout=1).stdout
            except (OSError, subprocess.TimeoutExpired):
                return None
            loud = re.search(r"Volume: ([0-9]+)[.,]([0-9]+)", said)
            return ALL_MUTED if "MUTED" in said or (loud and int(loud[1]) == int(loud[2]) == 0) else None
    return None


class Player:
    """play(pcm, done): once; done(error or None) in the main loop. stop() is silent."""

    def __init__(self):
        Gst.init(None)
        self.pipeline = None

    def play(self, pcm, done):
        self.stop()
        pipeline = Gst.parse_launch(f"appsrc name=ton format=time caps={CAPS} ! audioconvert ! audioresample ! {SINK}")
        named(pipeline)
        sound = QUIET * 2 + bytes(pcm) + QUIET
        buffer = Gst.Buffer.new_wrapped(sound)
        buffer.pts, buffer.duration = 0, len(sound) // 2 * Gst.SECOND // 48000
        bus = pipeline.get_bus()
        bus.add_signal_watch()

        def over(_bus, message):
            if self.pipeline is pipeline and message.type in (Gst.MessageType.EOS, Gst.MessageType.ERROR):
                self.stop()
                done("Der Ton ließ sich nicht abspielen" if message.type == Gst.MessageType.ERROR else None)
        bus.connect("message", over)
        self.pipeline = pipeline
        if pipeline.set_state(Gst.State.PLAYING) == Gst.StateChangeReturn.FAILURE:
            self.stop()
            done("Der Ton ließ sich nicht abspielen")
            return
        source = pipeline.get_by_name("ton")
        source.emit("push-buffer", buffer)
        source.emit("end-of-stream")

        def listening():
            why = silenced(pipeline) if self.pipeline is pipeline else None
            if why:
                self.stop()
                done(why)
            return False
        GLib.timeout_add(350, listening)          # the sound system knows the stream by then; the tones have hardly begun

    def stop(self):
        pipeline, self.pipeline = self.pipeline, None
        if pipeline is not None:
            pipeline.set_state(Gst.State.NULL)
            pipeline.get_bus().remove_signal_watch()


class Listener:
    """start(heard, over, level): heard(link) for every link, over(error or None) at the end of the minute or when the
    microphone fails, level(0…1) for the picture – all in the main loop, none after stop()."""

    def __init__(self):
        Gst.init(None)
        self.pipeline = None
        self.timer = 0
        self.ear = []
        self.deaf = False             # while this device sounds itself

    def start(self, heard, over, level=lambda _loud: None, seconds=LISTEN_S, ear=None):
        """[ear]: what listens instead of a TonEmpfaenger (koppler.py); [seconds] None: until stop()."""
        self.deaf = False
        try:
            ear = [ear or lichat_core.TonEmpfaenger()]          # taken out in stop(): the core has only four, and callbacks live long
            pipeline = Gst.parse_launch(f"{SOURCE} ! audioconvert ! audioresample ! {CAPS} ! appsink name=ohr emit-signals=true sync=false")
            named(pipeline)
        except (ValueError, GLib.Error):
            GLib.idle_add(lambda: over("Das Mikrofon lässt sich nicht öffnen") and False)
            return
        self.pipeline, self.ear = pipeline, ear

        def tell(what, value):
            if self.pipeline is pipeline:
                what(value)
            return False

        def sample(sink):
            piece = sink.emit("pull-sample").get_buffer()
            pcm = piece.extract_dup(0, piece.get_size())
            GLib.idle_add(tell, level, max(map(abs, array("h", pcm)), default=0) / 32768)
            found = ear[0].hoeren(pcm) if ear and not self.deaf else None
            if found:
                GLib.idle_add(tell, heard, found)
            return Gst.FlowReturn.OK
        pipeline.get_by_name("ohr").connect("new-sample", sample)
        bus = pipeline.get_bus()
        bus.add_signal_watch()

        def end(error):
            if self.pipeline is pipeline:
                self.stop()
                over(error)
            return False
        bus.connect("message::error", lambda *_: end("Das Mikrofon lässt sich nicht öffnen"))
        if pipeline.set_state(Gst.State.PLAYING) == Gst.StateChangeReturn.FAILURE:
            end("Das Mikrofon lässt sich nicht öffnen")
            return
        if seconds:
            self.timer = GLib.timeout_add_seconds(seconds, lambda: (setattr(self, "timer", 0), end(None))[1])

    def stop(self):
        pipeline, self.pipeline = self.pipeline, None
        if self.timer:
            GLib.source_remove(self.timer)
            self.timer = 0
        if pipeline is not None:
            pipeline.set_state(Gst.State.NULL)           # the microphone's thread has ended after this
            self.ear.clear()
            pipeline.get_bus().remove_signal_watch()


class MorseTon:
    """The device of licht.Morsen as a tone: played, and heard with the microphone, never both at once. Nothing is recorded."""
    tone = True

    def __init__(self, level=lambda _loud: None, player=None, ear=None):
        self.level, self.player, self.ear = level, player or Player(), ear or Listener()

    def look(self, _morse, seen, failed):
        self.stop()
        self.ear.start(lambda found: [seen(event) for event in found], lambda error: failed(error or "Das Mikrofon ist wieder aus."), self.level,
                       seconds=None, ear=lichat_core.MorseOhr())

    def blink(self, times, done):
        self.ear.stop()
        self.level(0)
        self.player.play(lichat_core.morse_klang(times), done)

    def dark(self):
        self.player.stop()

    def stop(self):
        self.player.stop()
        self.ear.stop()
