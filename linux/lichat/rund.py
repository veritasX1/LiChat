"""Recording a round video message (f097): the computer's camera and microphone, at most 60 seconds, 480 × 480.

Two steps, because not every Ubuntu has an H.264 encoder for GStreamer, while ffmpeg is needed to send a video anyway: pictures and sound are
kept as they come (JPEG and PCM) in a private file in memory (klartext.py), and ffmpeg makes the MP4 at the end. The microphone runs only
while recording, not while one looks at oneself before."""

import os
import subprocess
import time
from pathlib import Path

import gi

gi.require_version("Gst", "1.0")
from gi.repository import Gdk, GLib, Gst  # noqa: E402

from . import klartext, recorder  # noqa: E402
from .account import LiChatError  # noqa: E402

SIDE = 480
LONGEST = 60
CAMERA = os.environ.get("LICHAT_KAMERA", "v4l2src")            # tests: "videotestsrc is-live=true"
NO_CAMERA = "Keine Kamera gefunden, oder ein anderes Programm benutzt sie gerade"
ROOM = 120 * 1024 * 1024


class Camera:
    """look(): the picture only. record(): into the file as well. stop(): (path) – then made(path) on another thread.
    [show](texture): what the camera sees, the same way round as it is sent (Olaf 28.12.). [failed](): no camera."""

    ROOM = ROOM                 # for the raw recording
    KEPT = ""                   # what is done to the picture before it is recorded

    def __init__(self, show, failed):
        Gst.init(None)
        self.show, self.failed = show, failed
        self.pipeline, self.file, self.timer, self.started = None, None, 0, 0.0
        self.overload = recorder.Overload()

    def look(self):
        return self._run("")

    def record(self):
        self._down()
        try:
            fd, name = klartext.file(".mkv", self.ROOM)
        except klartext.NoRoom as error:
            raise LiChatError(str(error)) from None
        os.close(fd)
        self.file, self.overload = Path(name), recorder.Overload()
        # by way of RGB: jpegenc takes a camera's Y'CbCr as it is, and white came out grey, black not black
        good = self._run("t. ! queue max-size-time=3000000000 max-size-buffers=0 max-size-bytes=0 " + self.KEPT + "! videoconvert ! video/x-raw,format=RGB ! jpegenc quality=88 ! mux. "
                         f"{recorder.SOURCE} ! audioconvert ! audioresample ! audio/x-raw,channels=1,rate=44100 ! {recorder.LEVEL} "
                         f"! queue max-size-time=3000000000 max-size-buffers=0 max-size-bytes=0 ! mux. matroskamux name=mux ! filesink location=\"{name}\"")
        self.started = time.monotonic()
        if not good:
            self.drop()
        return good

    def _run(self, more):
        return self._start(
            f"{CAMERA} ! videoconvert ! aspectratiocrop aspect-ratio=1/1 ! videoscale ! videorate "
            f"! video/x-raw,format=I420,width={SIDE},height={SIDE},framerate=30/1,pixel-aspect-ratio=1/1 ! tee name=t "
            "t. ! queue leaky=downstream max-size-buffers=2 ! videoconvert ! video/x-raw,format=RGBA "
            "! appsink name=bild sync=false max-buffers=1 drop=true " + more)

    def _start(self, line):
        """[line]: a pipeline with an appsink „bild“ that gives RGBA to be shown."""
        self._down()
        try:
            self.pipeline = Gst.parse_launch(line)
        except GLib.Error:
            self.pipeline = None
            return False
        self.pictures = self.pipeline.get_by_name("bild")
        if self.pipeline.set_state(Gst.State.PLAYING) == Gst.StateChangeReturn.FAILURE:
            self._down()
            return False
        self.timer = GLib.timeout_add(33, self._tick)
        return True

    def _tick(self):
        while (message := self.pipeline.get_bus().pop_filtered(Gst.MessageType.ERROR | Gst.MessageType.ELEMENT)) is not None:
            if message.type == Gst.MessageType.ERROR:
                self.timer = 0
                self.drop()
                self.failed()
                return False
            if (loud := recorder.peak(message)) is not None:
                self.overload.heard(loud)
        sample = self.pictures.emit("try-pull-sample", 0)
        if sample is not None:
            buffer, shape = sample.get_buffer(), sample.get_caps().get_structure(0)
            wide, high = shape.get_value("width"), shape.get_value("height")
            self.show(Gdk.MemoryTexture.new(wide, high, Gdk.MemoryFormat.R8G8B8A8, GLib.Bytes.new(buffer.extract_dup(0, buffer.get_size())), wide * 4))
        return True

    @property
    def recording(self):
        return self.pipeline is not None and self.file is not None

    @property
    def seconds(self):
        return time.monotonic() - self.started if self.recording else 0.0

    def stop(self):
        """Ends the recording and lets go of camera and microphone. → the raw file, now the caller's."""
        file, self.file = self.file, None
        if file is not None and self.pipeline is not None:
            self.pipeline.send_event(Gst.Event.new_eos())
            self.pipeline.get_bus().timed_pop_filtered(3 * Gst.SECOND, Gst.MessageType.EOS | Gst.MessageType.ERROR)
        self._down()
        return file

    def drop(self):
        """Everything off, nothing kept."""
        self._down()
        if self.file is not None:
            self.file.unlink(missing_ok=True)
            self.file = None

    def _down(self):
        if self.timer:
            GLib.source_remove(self.timer)
            self.timer = 0
        pipeline, self.pipeline = self.pipeline, None
        if pipeline is not None:
            pipeline.set_state(Gst.State.NULL)


def made(raw):
    """The raw recording as what is sent: (MP4, seconds, small JPEG). The raw file goes, whatever happens."""
    only = ("-protocol_whitelist", "file")
    try:
        with klartext.folder(16 * 1024 * 1024) as folder:
            target, still = Path(folder) / "rund.mp4", Path(folder) / "rund.jpg"
            subprocess.run(["ffmpeg", "-v", "error", "-y", *only, "-i", str(raw), "-t", str(LONGEST), "-map", "0:v:0", "-map", "0:a:0?", "-map_metadata", "-1",
                            "-vf", f"scale={SIDE}:{SIDE},fps=30,format=yuv420p", "-c:v", "libx264", "-preset", "veryfast", "-crf", "25", "-maxrate", "1500k", "-bufsize", "3M",
                            "-c:a", "aac", "-b:a", "64k", "-movflags", "+faststart", str(target)], capture_output=True, timeout=300, check=True)
            subprocess.run(["ffmpeg", "-v", "error", "-y", *only, "-i", str(target), "-frames:v", "1", "-vf", "scale=320:320", "-q:v", "5", str(still)],
                           capture_output=True, timeout=60, check=True)
            told = subprocess.run(["ffprobe", "-v", "error", *only, "-show_entries", "format=duration", "-of", "csv=p=0", str(target)], capture_output=True, timeout=60)
            return target.read_bytes(), min(float(told.stdout), LONGEST), still.read_bytes()
    except FileNotFoundError:
        raise LiChatError("Für Videonachrichten fehlt ffmpeg") from None
    except (OSError, ValueError, subprocess.SubprocessError):
        raise LiChatError("Die Aufnahme lässt sich nicht verarbeiten") from None
    finally:
        raw.unlink(missing_ok=True)
