"""The two pictures of a video call (1ce3a760): what LiChat draws, and which cameras there are. For the line see leitung.py."""

import os
import threading

import gi

gi.require_version("Gdk", "4.0")
gi.require_version("Gst", "1.0")
from gi.repository import Gdk, GLib, GObject, Gst  # noqa: E402

CAMERA = os.environ.get("LICHAT_KAMERA", "")            # tests: "videotestsrc is-live=true"


class Bild(GObject.Object, Gdk.Paintable):
    """The newest picture, for any Gtk.Picture. Without one it is empty (0 × 0). sample() comes from GStreamer's threads, the rest is for the main loop."""

    def __init__(self):
        super().__init__()
        self.texture, self.shape = None, (0, 0)
        self.lock, self.next, self.waits = threading.Lock(), None, False

    def sample(self, sample):
        shape, buffer = sample.get_caps().get_structure(0), sample.get_buffer()
        wide, high = shape.get_value("width"), shape.get_value("height")
        self._soon(Gdk.MemoryTexture.new(wide, high, Gdk.MemoryFormat.R8G8B8A8, GLib.Bytes.new(buffer.extract_dup(0, buffer.get_size())), wide * 4))

    def clear(self):
        self._soon(None)

    def _soon(self, texture):
        """A main loop that is busy gets only the last one."""
        with self.lock:
            self.next = texture
            if self.waits:
                return
            self.waits = True
        GLib.idle_add(self._show)

    def _show(self):
        with self.lock:
            self.texture, self.next, self.waits = self.next, None, False
        shape = (self.texture.get_width(), self.texture.get_height()) if self.texture else (0, 0)
        if shape != self.shape:
            self.shape = shape
            self.invalidate_size()
        self.invalidate_contents()
        return False

    def do_get_intrinsic_width(self):
        return self.shape[0]

    def do_get_intrinsic_height(self):
        return self.shape[1]

    def do_get_intrinsic_aspect_ratio(self):
        return self.shape[0] / self.shape[1] if self.shape[1] else 0.0

    def do_snapshot(self, snapshot, width, height):
        if self.texture:
            self.texture.snapshot(snapshot, width, height)


def cameras():
    """[(id, name)] – none of them is switched on by asking."""
    if CAMERA:
        return [("probe", "Testbild")]
    Gst.init(None)
    monitor = Gst.DeviceMonitor.new()
    monitor.add_filter("Video/Source", None)
    if not monitor.start():
        return []
    found = {}
    for device in monitor.get_devices() or []:
        how = device.get_properties()
        path = how and (how.get_string("api.v4l2.path") or how.get_string("device.path"))
        if path:
            found.setdefault(path, device.get_display_name())
    monitor.stop()
    return sorted(found.items())


def source(which=None):
    """The camera [which], or the first one."""
    if CAMERA:
        return CAMERA
    return "v4l2src" + (f" device={which}" if which and which.startswith("/dev/video") and which[10:].isdigit() else "")
