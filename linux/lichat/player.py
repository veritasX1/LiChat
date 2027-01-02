"""Sound and moving pictures in the window: a clip, a voice message, a moving sticker (7fb41993).

Not Gtk.MediaFile: its GstPlay lets go of objects on a thread of its own and crashed or hung when one clip followed the other quickly
(Michelle 27.12.). Here only GStreamer's own threads work in the background; pictures, messages and the end are fetched on the main
thread, by one timer, and close() takes everything down there before anything else happens. Times in microseconds, as Gtk has them.

The loudspeaker is named, never looked for: without a sound service GStreamer's search ends at OpenAL and ALSA's PipeWire part, which
waits for itself for ever when it is taken down (27.12.) – and the window with it."""

import os
import socket
import threading
from pathlib import Path

import gi

gi.require_version("Gst", "1.0")
from gi.repository import Gdk, GLib, Gst  # noqa: E402

TICK_MS = 16
WITH_PICTURE, WITH_SOUND = 1, 2         # GstPlayFlags
MOST = 4096                             # the longest side of a picture that is played
SINK = (f"capsfilter caps=\"video/x-raw,width=[1,{MOST}],height=[1,{MOST}]\" ! "
        "videoconvert ! videoflip video-direction=auto ! videoscale ! video/x-raw,format=RGBA,pixel-aspect-ratio=1/1 "
        "! appsink name=bild max-buffers=1 drop=true sync=true emit-signals=false enable-last-sample=false")


NO_SOUND = "Kein Ton möglich: Der Tondienst des Rechners antwortet nicht."
TOO_LARGE = f"Das Video lässt sich hier nicht abspielen. Das Bild ist größer als {MOST} × {MOST} Punkte."


def sound_there():
    """Whether the sound service answers (PipeWire speaks PulseAudio's language too)."""
    where = os.environ.get("PULSE_SERVER") or f"unix:{os.environ.get('XDG_RUNTIME_DIR', f'/run/user/{os.getuid()}')}/pulse/native"
    path = where.rpartition("unix:")[2]
    if not path.startswith("/"):
        return ":" in where                                  # another computer: it will show
    with socket.socket(socket.AF_UNIX) as s:
        s.settimeout(0.5)
        try:
            s.connect(path)
            return True
        except OSError:
            return False


def loudspeaker():
    """Where sound goes, with LiChat's name in the sound settings – or None."""
    if chosen := os.environ.get("LICHAT_LAUTSPRECHER"):
        return Gst.parse_bin_from_description(chosen, True)
    sink = Gst.ElementFactory.make("pulsesink") if sound_there() else None
    if sink is not None:
        sink.set_property("client-name", "LiChat")
        sink.set_property("stream-properties", Gst.Structure.new_from_string(
            "props,application.name=(string)LiChat,application.id=(string)io.github.veritasx1.LiChat,application.icon_name=(string)io.github.veritasx1.LiChat"))
    return sink


def get_ready():
    """The very first time GStreamer looks through all its parts, which takes seconds – beside the window, not when the first clip is to play."""
    threading.Thread(target=Gst.init, args=(None,), name="GStreamer", daemon=True).start()


class Player:
    """[on_picture]: every new picture as a texture (without it: only sound). [on_ended]: once at the end, not in a [loop].
    [owner]: a widget – what plays in it ends with it and rests while it is not to be seen.
    [on_refused]: told in words when its pictures are too large to be played."""

    def __init__(self, path, on_picture=None, on_ended=None, sound=True, loop=False, owner=None, on_refused=None):
        Gst.init(None)
        self.uri, self.on_picture, self.on_ended, self.loop = Path(path).absolute().as_uri(), on_picture, on_ended, loop
        self.on_refused = on_refused
        self.owner, self.was_there = owner.weak_ref() if owner is not None else None, False
        self.playing = self.ended = self.ready = self.muted = False
        self.error = self.pipeline = self.pictures = self.seek_to = None
        self.last, self.resting, self.rate = 0, False, 1.0
        self._build(sound)
        self.timer = GLib.timeout_add(TICK_MS, self._tick)

    def _build(self, sound):
        speaker = loudspeaker() if sound else None
        if sound and speaker is None and not self.on_picture:
            self.error = NO_SOUND
            return
        sound = speaker is not None
        self.sound, self.ready, self.shown = sound, False, False
        pipeline = Gst.ElementFactory.make("playbin")
        if pipeline is None:
            self.error = "GStreamer fehlt"
            return
        pipeline.set_property("uri", self.uri)
        pipeline.set_property("flags", (WITH_PICTURE if self.on_picture else 0) | (WITH_SOUND if sound else 0))
        # both always named, also what is switched off: playbin tries every one it finds even then
        pipeline.set_property("audio-sink", speaker or Gst.ElementFactory.make("fakesink"))
        if sound:
            try:            # faster without a higher voice
                pipeline.set_property("audio-filter", Gst.parse_bin_from_description("audioconvert ! scaletempo ! audioconvert ! audioresample", True))
            except GLib.Error:
                pass
        self.pictures = None
        if self.on_picture:
            try:
                sink = Gst.parse_bin_from_description(SINK, True)
            except GLib.Error as error:
                self.error = str(error)
                return
            self.pictures = sink.get_by_name("bild")
            pipeline.set_property("video-sink", sink)
        else:
            pipeline.set_property("video-sink", Gst.ElementFactory.make("fakesink"))
        pipeline.set_property("mute", self.muted)
        self.pipeline = pipeline
        pipeline.set_state(Gst.State.PLAYING if self.playing else Gst.State.PAUSED)

    # what goes on

    def _tick(self):
        if self.owner is not None:
            widget = self.owner()
            there = widget is not None and widget.get_root() is not None
            if widget is None or self.was_there and not there:
                self.timer = 0
                self.close()
                return False
            self.was_there = self.was_there or there
            if there and self.resting == widget.get_mapped():
                self.resting = not self.resting
                self._go()
        bus = self.pipeline.get_bus() if self.pipeline is not None else None
        while bus is not None and self.pipeline is not None:
            message = bus.pop_filtered(Gst.MessageType.ERROR | Gst.MessageType.EOS | Gst.MessageType.ASYNC_DONE)
            if message is None:
                break
            if message.type == Gst.MessageType.ASYNC_DONE:
                self.ready = True
                if self.seek_to is not None:
                    self.seek(self.seek_to)
            elif message.type == Gst.MessageType.EOS:
                self._over()
            else:
                self._broken(message.parse_error()[0].message)
                break
        if self.pictures is not None and self.pipeline is not None:
            if self._too_large():
                self._refuse()
            else:
                self._picture()
        return self.timer != 0

    def _too_large(self):
        """By the size in the clip itself: on the way to the sink it has been made smaller already."""
        pad = self.pipeline.emit("get-video-pad", 0)
        caps = pad.get_current_caps() if pad is not None else None
        if caps is None or caps.get_size() == 0:
            return False
        form = caps.get_structure(0)
        return max(form.get_value("width") or 0, form.get_value("height") or 0) > MOST

    def _refuse(self):
        self._down()
        self.error, self.playing = TOO_LARGE, False
        if self.on_refused:
            self.on_refused(TOO_LARGE)

    def _picture(self):
        # the first one before anything else, also when it is held from the start: asking for a sample throws it away
        sample = self.pictures.emit("try-pull-preroll", 0) if not self.shown else None
        if sample is None and self.playing:
            sample = self.pictures.emit("try-pull-sample", 0)
        if sample is None:
            return
        form = sample.get_caps().get_structure(0)
        width, height, data = form.get_value("width"), form.get_value("height"), sample.get_buffer()
        if not (0 < width <= MOST and 0 < height <= MOST):
            self._refuse()
            return
        self.shown = True
        self.on_picture(Gdk.MemoryTexture.new(width, height, Gdk.MemoryFormat.R8G8B8A8, GLib.Bytes.new(data.extract_dup(0, data.get_size())), width * 4))

    def _over(self):
        if self.loop:
            self.seek(0)
            return
        self.ended = True
        self.last = self.get_duration() or self.last
        if self.on_ended:
            self.on_ended()

    def _broken(self, text):
        sound = self.sound
        self._down()
        if sound and self.on_picture:                       # no way to play sound here: the pictures at least
            self._build(False)
        else:
            self.error, self.playing = text, False

    def _go(self):
        if self.pipeline is not None:
            self.pipeline.set_state(Gst.State.PLAYING if self.playing and not self.resting else Gst.State.PAUSED)

    def _down(self):
        pipeline, self.pipeline, self.pictures = self.pipeline, None, None
        if pipeline is not None:
            pipeline.set_state(Gst.State.NULL)              # waits until its threads have ended

    # what is asked of it

    def play(self):
        self.set_playing(True)

    def set_playing(self, on):
        if self.error is None and on != self.playing:
            self.playing = on
            self._go()

    def get_playing(self):
        return self.playing and not self.ended

    def set_muted(self, on):
        self.muted = on
        if self.pipeline is not None:
            self.pipeline.set_property("mute", on)

    def seek(self, to):
        self.ended, self.last = False, to
        if self.pipeline is None or not self.ready:
            self.seek_to = to
            return
        self.seek_to = None
        self.pipeline.seek(self.rate, Gst.Format.TIME, Gst.SeekFlags.FLUSH | Gst.SeekFlags.ACCURATE, Gst.SeekType.SET, max(0, int(to)) * 1000,
                           Gst.SeekType.NONE, 0)

    def set_rate(self, rate):
        """1.0 as recorded, 2.0 in half the time, from where it is."""
        if rate != self.rate:
            at = self.seek_to if self.seek_to is not None else self.get_timestamp()
            self.rate = rate
            self.seek(at)

    def get_timestamp(self):
        if self.pipeline is not None and self.ready and not self.ended and self.seek_to is None:
            known, at = self.pipeline.query_position(Gst.Format.TIME)
            if known:
                self.last = at // 1000
        return self.last

    def get_duration(self):
        known, length = self.pipeline.query_duration(Gst.Format.TIME) if self.pipeline is not None else (False, 0)
        return max(0, length) // 1000 if known else 0

    def get_ended(self):
        return self.ended

    def get_error(self):
        return self.error

    def is_prepared(self):
        return self.ready

    def close(self):
        """Everything ends here and now; may be called twice."""
        if self.timer:
            GLib.source_remove(self.timer)
            self.timer = 0
        self.playing = False
        self.on_picture = self.on_ended = self.on_refused = None
        self._down()
