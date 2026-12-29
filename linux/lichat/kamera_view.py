"""A photo with this computer's camera (f082, 607207cd): „+“, „Kamera“ – look, take it, take it again or use it. Used, it waits in the
input like every other photo. The camera is on only while one looks into it, the microphone never. The picture is only in memory
here and has never been a file: no place, no time, no name of the camera in it."""

import io

import gi

gi.require_version("Gst", "1.0")
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gst, Gtk  # noqa: E402
from PIL import Image  # noqa: E402

from . import rund  # noqa: E402
from .photo_view import in_size, take_in, texture_of  # noqa: E402

WIDE, HIGH = 480, 360          # how large one sees oneself


class Still(rund.Camera):
    """look(): the picture, the same way round as the photo (Olaf 28.12.). take(): the photo as the others see it, in all of the camera's pixels, as JPEG."""

    def look(self):
        return self._start(
            f"{rund.CAMERA} ! videoconvert ! tee name=t "
            f"t. ! queue leaky=downstream max-size-buffers=2 ! videoscale ! video/x-raw,width={WIDE * 2},pixel-aspect-ratio=1/1 "
            "! videoconvert ! video/x-raw,format=RGBA ! appsink name=bild sync=false max-buffers=1 drop=true "
            "t. ! queue leaky=downstream max-size-buffers=1 ! videorate max-rate=8 ! videoconvert ! video/x-raw,format=RGB "
            "! appsink name=foto sync=false max-buffers=1 drop=true")

    def take(self):
        """The photo, and the camera is off; None: it has not seen anything yet."""
        sample = self.pipeline.get_by_name("foto").emit("try-pull-sample", Gst.SECOND) if self.pipeline is not None else None
        if sample is None:
            return None
        shape, buffer = sample.get_caps().get_structure(0), sample.get_buffer()
        wide, high = shape.get_value("width"), shape.get_value("height")
        photo = Image.frombytes("RGB", (wide, high), buffer.extract_dup(0, buffer.get_size()), "raw", "RGB", (wide * 3 + 3) // 4 * 4)
        self.drop()
        out = io.BytesIO()
        photo.save(out, "JPEG", quality=95)
        return out.getvalue()


class PhotoMaker:
    """The dialog. photo: what was taken, or None while one looks. [cid]: the conversation it is for, whichever is open later."""

    def __init__(self, window, cid):
        self.window, self.cid, self.photo = window, cid, None
        self.picture = Gtk.Picture(can_shrink=True, content_fit=Gtk.ContentFit.CONTAIN)
        frame = Gtk.Overlay(child=in_size(self.picture, WIDE, HIGH), css_classes=["lichat-camera"], overflow=Gtk.Overflow.HIDDEN, halign=Gtk.Align.CENTER)
        self.line = Gtk.Label(css_classes=["lichat-subtitle"], wrap=True, justify=Gtk.Justification.CENTER, visible=False)          # else the dialog keeps room for it
        self.again = Gtk.Button(label="Neu aufnehmen", css_classes=["pill"])
        self.main = Gtk.Button(css_classes=["pill", "suggested-action"])
        self.again.connect("clicked", lambda *_: self.look())
        self.main.connect("clicked", lambda *_: self.use() if self.photo else self.take())
        buttons = Gtk.Box(spacing=10, halign=Gtk.Align.CENTER)
        buttons.append(self.again)
        buttons.append(self.main)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16, margin_start=24, margin_end=24, margin_top=6, margin_bottom=24)
        for child in (frame, self.line, buttons):
            box.append(child)
        page = Adw.ToolbarView(content=box)
        page.add_top_bar(Adw.HeaderBar(title_widget=Adw.WindowTitle(title="Kamera", subtitle=f"Für {window.account.title(cid)}")))
        self.dialog = Adw.Dialog(title="Kamera", child=page)
        self.dialog.connect("closed", lambda *_: self.over())
        self.camera = Still(self.picture.set_paintable, self.no_camera)
        self.dialog.present(window)
        self.look()

    def look(self):
        self.photo = None
        self.picture.set_paintable(None)
        self.say("Aufnehmen")
        self.main.grab_focus()
        self.dark = self.window.screen_locked
        if not self.dark and not self.camera.look():
            self.no_camera()

    def screen(self, locked):
        """Nobody sits before a locked screen: the camera is off until it is unlocked."""
        if locked and self.camera.pipeline is not None:
            self.camera.drop()
            self.picture.set_paintable(None)
            self.dark = True
        elif not locked and self.dark:
            self.look()

    def say(self, main, line=""):
        self.main.set_label(main)
        self.main.set_sensitive(line == "")
        self.again.set_visible(self.photo is not None)
        self.line.set_label(line)
        self.line.set_visible(bool(line))

    def no_camera(self):
        self.say("Aufnehmen", rund.NO_CAMERA)

    def take(self):
        self.photo = self.camera.take()
        if self.photo is not None:
            self.picture.set_paintable(texture_of(self.photo))
            self.say("Foto verwenden")

    def use(self):
        photo = self.photo
        self.window.stage_after(lambda: ([take_in(photo, "Foto.jpg")], None), self.cid)
        self.dialog.close()

    def over(self):
        self.camera.drop()
        self.photo = None
        self.window.photo_maker = None


class CameraUI:
    """Mixed into app.Window."""

    photo_maker = status_camera = None

    def camera_dialogs(self):
        """Every dialog that is looking through the camera."""
        return [d for d in (self.round_maker, self.photo_maker, self.status_camera) if d is not None]

    def make_photo(self):
        if self.phone_holds_camera():
            return
        if self.current is not None and not self.composing and self.photo_maker is None and self.round_maker is None:
            self.photo_maker = PhotoMaker(self, self.current)
