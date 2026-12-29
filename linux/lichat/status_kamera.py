"""A photo or a clip for the status straight from this computer's camera (4785b820). One looks at oneself, takes a photo or records up to
30 seconds, and it lies in „Neuer Status“ like a chosen one. The camera is on only while this is open, the microphone only while recording."""

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib, Gtk  # noqa: E402

from . import recorder, rund  # noqa: E402
from .kamera_view import HIGH, WIDE, Still  # noqa: E402
from .photo_view import in_size  # noqa: E402
from .status import CLIP_S  # noqa: E402

READY = f"Ein Video ist höchstens {CLIP_S} Sekunden lang. Das Mikrofon hört erst mit, wenn du aufnimmst."


class Film(Still):
    """look() and take() as for a photo; record() keeps the whole picture, not a square."""
    ROOM = 220 * 1024 * 1024
    KEPT = "! videoscale ! video/x-raw,width=[1,1280],height=[1,720],pixel-aspect-ratio=1/1 "         # only here: before the tee, the small picture on the screen would decide the size

    def _run(self, more):
        return self._start(
            f"{rund.CAMERA} ! videoconvert ! videorate ! video/x-raw,format=I420,framerate=30/1 ! tee name=t "
            f"t. ! queue leaky=downstream max-size-buffers=2 ! videoscale ! video/x-raw,width={WIDE * 2},pixel-aspect-ratio=1/1 ! videoconvert ! video/x-raw,format=RGBA "
            "! appsink name=bild sync=false max-buffers=1 drop=true " + more)


class StatusCamera:
    """The dialog. [taken](photo, film): the bytes of a photo, or the raw file of a clip, which is the caller's from then on."""

    def __init__(self, window, parent, taken):
        self.window, self.taken, self.timer, self.dark, self.lost = window, taken, 0, False, False
        self.picture = Gtk.Picture(can_shrink=True, content_fit=Gtk.ContentFit.CONTAIN)
        frame = Gtk.Overlay(child=in_size(self.picture, WIDE, HIGH), css_classes=["lichat-camera"], overflow=Gtk.Overflow.HIDDEN, halign=Gtk.Align.CENTER)
        self.line = Gtk.Label(css_classes=["lichat-subtitle"], wrap=True, justify=Gtk.Justification.CENTER)
        self.photo = Gtk.Button(label="Foto", css_classes=["pill"])
        self.film = Gtk.Button(css_classes=["pill"])
        self.photo.connect("clicked", lambda *_: self.take())
        self.film.connect("clicked", lambda *_: self.finish() if self.camera.recording else self.record())
        buttons = Gtk.Box(spacing=10, halign=Gtk.Align.CENTER)
        buttons.append(self.photo)
        buttons.append(self.film)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16, margin_start=24, margin_end=24, margin_top=6, margin_bottom=24)
        for child in (frame, self.line, buttons):
            box.append(child)
        page = Adw.ToolbarView(content=box)
        page.add_top_bar(Adw.HeaderBar(title_widget=Adw.WindowTitle(title="Kamera", subtitle="Für deinen Status")))
        self.dialog = Adw.Dialog(title="Kamera", child=page)
        self.dialog.connect("closed", lambda *_: self.over())
        self.camera = Film(self.picture.set_paintable, self.no_camera)
        window.status_camera = self
        self.dialog.present(parent)
        self.look()

    def show(self, line, ready=True):
        on = self.camera.recording
        self.line.set_label(line)
        self.photo.set_visible(not on)
        self.photo.set_sensitive(ready)
        self.film.set_sensitive(ready)
        self.film.set_label("Beenden" if on else "Video aufnehmen")
        self.film.remove_css_class("suggested-action" if on else "destructive-action")
        self.film.add_css_class("destructive-action" if on else "suggested-action")

    def look(self):
        self.dark = self.window.screen_locked
        self.show(READY, ready=not self.dark)
        if not self.dark and not self.camera.look():
            self.no_camera()

    def no_camera(self):
        self.lost = True
        self.show(rund.NO_CAMERA, ready=False)

    def screen(self, locked):
        """Nobody sits before a locked screen: a recording ends and waits in „Neuer Status“, else the camera is off until it is unlocked."""
        if locked and self.camera.recording and self.camera.seconds >= 1:
            self.finish()
        elif locked and self.camera.pipeline is not None:
            self.camera.drop()
            self.picture.set_paintable(None)
            self.dark = True
            self.show("", ready=False)
        elif not locked and self.dark:
            self.look()

    def take(self):
        photo = self.camera.take()
        if photo is not None:                    # else: it has not seen anything yet
            self.taken(photo, None)
            self.dialog.close()

    def record(self):
        if self.window.phone_holds_mic():
            self.show("Während eines Anrufs geht nur ein Foto.")
            return
        try:
            good = self.camera.record()
        except rund.LiChatError as error:
            self.look()
            self.line.set_label(str(error))
            return
        if not good:
            self.no_camera()
            return
        self.window.pause_voice()
        self.tick()
        self.timer = GLib.timeout_add(200, self.tick)

    def tick(self):
        if not self.camera.recording:
            self.timer = 0
            return False
        seconds = self.camera.seconds
        self.show(f"{int(seconds) // 60}:{int(seconds) % 60:02d} von {CLIP_S // 60}:{CLIP_S % 60:02d}" + (f"\n{recorder.TOO_LOUD}" if self.camera.overload.found else ""))
        if seconds >= CLIP_S:
            self.timer = 0
            self.finish()
            return False
        return True

    def finish(self):
        if self.camera.seconds < 1:
            return                               # a double click on the button
        film = self.camera.stop()
        self.taken(None, film)
        self.dialog.close()

    def over(self):
        """Closed, however: camera and microphone off, nothing readable stays."""
        if self.timer:
            GLib.source_remove(self.timer)
            self.timer = 0
        self.camera.drop()
        self.window.status_camera = None
