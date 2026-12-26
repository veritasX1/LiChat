"""Pairing by sound (327fac86): playing a link and listening for one, through GStreamer. The sound itself is made and heard in
the core (core/src/ton.rs, ggwave). The microphone's samples only run through – nothing is written anywhere, and it is open
only while a Listener runs: until a link, the end of its minute or stop()."""

import os
from array import array

import gi

gi.require_version("Gst", "1.0")
from gi.repository import GLib, Gst  # noqa: E402

try:
    from . import lichat_core
except ImportError:
    import lichat_core

CAPS = "audio/x-raw,format=S16LE,rate=48000,channels=1,layout=interleaved"
SOURCE = os.environ.get("LICHAT_MIKROFON", "autoaudiosrc")
SINK = os.environ.get("LICHAT_LAUTSPRECHER", "autoaudiosink")
LISTEN_S = 60
QUIET = bytes(48000 // 5 * 2)          # a loudspeaker that wakes up swallows the first moment


class Player:
    """play(pcm, done): once; done(error or None) in the main loop. stop() is silent."""

    def __init__(self):
        Gst.init(None)
        self.pipeline = None

    def play(self, pcm, done):
        self.stop()
        pipeline = Gst.parse_launch(f"appsrc name=ton format=time caps={CAPS} ! audioconvert ! audioresample ! {SINK}")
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

    def start(self, heard, over, level=lambda _loud: None, seconds=LISTEN_S):
        try:
            ear = [lichat_core.TonEmpfaenger()]          # taken out in stop(): the core has only four, and callbacks live long
            pipeline = Gst.parse_launch(f"{SOURCE} ! audioconvert ! audioresample ! {CAPS} ! appsink name=ohr emit-signals=true sync=false")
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
            found = ear[0].hoeren(pcm) if ear else None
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
