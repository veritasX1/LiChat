"""Which part of a photo becomes the profile, group or contact picture (Olaf, afaa478e): the photo under a circle, moved and enlarged, like
„Bewegen und skalieren“ on the iPhone. The arithmetic is ausschnitt.py, the words are those of Android."""
import math
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, GLib, Graphene, Gsk, Gtk  # noqa: E402

from .account import Account, LiChatError  # noqa: E402
from .ausschnitt import ZOOM_MAX, Crop  # noqa: E402

CANVAS, CIRCLE = 420, 360
SHOWN = 2400                # longer side of what is drawn: enough for the circle at five times
LARGER, FURTHER = 1.2, 0.1          # one press; the way in circle widths


class CutCanvas(Gtk.Widget):
    """The photo, dark outside the circle. [changed]() after every move."""

    def __init__(self, texture, size, changed=lambda: None):
        super().__init__(focusable=True, overflow=Gtk.Overflow.HIDDEN, width_request=CANVAS, height_request=CANVAS, halign=Gtk.Align.CENTER,
                         css_classes=["lichat-cut"], accessible_role=Gtk.AccessibleRole.IMG)
        self.texture, self.size, self.crop, self.changed = texture, size, Crop(), changed
        self.pointer = (CANVAS / 2, CANVAS / 2)
        self.update_property([Gtk.AccessibleProperty.LABEL, Gtk.AccessibleProperty.DESCRIPTION],
                             ["Bildausschnitt", "Pfeiltasten verschieben das Bild, Plus und Minus ändern die Größe"])
        motion = Gtk.EventControllerMotion()
        motion.connect("motion", lambda _c, x, y: setattr(self, "pointer", (x, y)))
        scroll = Gtk.EventControllerScroll(flags=Gtk.EventControllerScrollFlags.VERTICAL)
        scroll.connect("scroll", lambda c, _dx, dy: self.larger(LARGER ** (-dy if c.get_unit() == Gdk.ScrollUnit.WHEEL else -dy / 30), *self.pointer))
        pinch = Gtk.GestureZoom()
        pinch.connect("begin", lambda *_: setattr(self, "pinched", self.crop.zoom))
        pinch.connect("scale-changed", lambda g, s: self.larger(self.pinched * s / self.crop.zoom, *(g.get_bounding_box_center()[1:] or self.pointer)))
        drag = Gtk.GestureDrag()
        drag.connect("drag-begin", lambda *_: (self.grab_focus(), setattr(self, "dragged", (0, 0))))
        drag.connect("drag-update", self.on_drag)
        keys = Gtk.EventControllerKey()
        keys.connect("key-pressed", self.on_key)
        for controller in (motion, scroll, pinch, drag, keys):
            self.add_controller(controller)

    def show_crop(self, crop):
        self.crop = crop
        self.queue_draw()
        self.changed()
        return True

    def on_drag(self, _gesture, x, y):
        """The photo goes with the pointer."""
        right, down, self.dragged = x - self.dragged[0], y - self.dragged[1], (x, y)
        self.show_crop(self.crop.moved(*self.size, right / CIRCLE, down / CIRCLE))

    def larger(self, factor, x=None, y=None):
        """[x, y]: what is seen there stays there."""
        right, down = (0, 0) if x is None else ((x - self.get_width() / 2) / CIRCLE, (y - self.get_height() / 2) / CIRCLE)
        return self.show_crop(self.crop.larger(*self.size, factor, right, down))

    def on_key(self, _controller, key, _code, state):
        ways = {Gdk.KEY_Left: (-1, 0), Gdk.KEY_Right: (1, 0), Gdk.KEY_Up: (0, -1), Gdk.KEY_Down: (0, 1)}
        if key in ways:
            return self.show_crop(self.crop.moved(*self.size, *(FURTHER * way for way in ways[key])))
        if key in (Gdk.KEY_plus, Gdk.KEY_KP_Add, Gdk.KEY_minus, Gdk.KEY_KP_Subtract):
            return self.larger(LARGER if key in (Gdk.KEY_plus, Gdk.KEY_KP_Add) else 1 / LARGER)
        if key in (Gdk.KEY_Return, Gdk.KEY_KP_Enter):
            return self.activate_default()
        return self.show_crop(Crop()) if key in (Gdk.KEY_0, Gdk.KEY_KP_0) else False

    def do_measure(self, _orientation, _for_size):
        return CANVAS, CANVAS, -1, -1

    def do_snapshot(self, snapshot):
        width, height = self.get_width(), self.get_height()
        scale = CIRCLE * self.crop.zoom / min(self.size)
        wide, high = (points * scale for points in self.size)
        snapshot.append_scaled_texture(self.texture, Gsk.ScalingFilter.TRILINEAR, Graphene.Rect().init(
            width / 2 - self.crop.x * wide, height / 2 - self.crop.y * high, wide, high))
        cr = snapshot.append_cairo(Graphene.Rect().init(0, 0, width, height))
        cr.set_fill_rule(1)          # even-odd: all but the circle
        cr.rectangle(0, 0, width, height)
        cr.arc(width / 2, height / 2, CIRCLE / 2, 0, 2 * math.pi)
        cr.set_source_rgba(0, 0, 0, 0.6)
        cr.fill()
        cr.arc(width / 2, height / 2, CIRCLE / 2, 0, 2 * math.pi)
        cr.set_source_rgba(1, 1, 1, 0.9)
        cr.set_line_width(1.5)
        cr.stroke()


class CutUI:
    """Mixed into app.Window."""

    cut_dialog = None

    def cut_picture(self, path, then):
        """[then](the file's bytes, crop) after „Fertig“; „Abbrechen“ and nothing has happened."""
        from .app import Worker

        def read():
            try:
                data = Path(path).read_bytes()
            except (OSError, TypeError):
                raise LiChatError("Dieses Foto lässt sich nicht lesen") from None
            picture = Account._read_picture(data)
            size = picture.size
            picture.thumbnail((SHOWN, SHOWN))
            return data, size, picture.width, picture.height, picture.tobytes()

        def there(found, error):
            if error:
                self.show_notice(error)
                return
            data, size, width, height, points = found
            self.ask_cut(Gdk.MemoryTexture.new(width, height, Gdk.MemoryFormat.R8G8B8, GLib.Bytes.new(points), width * 3), size, lambda crop: then(data, crop))
        Worker.wait(read, there)

    def ask_cut(self, texture, size, then):
        dialog = self.cut_dialog = Adw.Dialog(title="Bewegen und skalieren", content_width=CANVAS + 40)
        slider = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 1, 0.01)
        canvas = dialog.canvas = CutCanvas(texture, size, lambda: slider.set_value(math.log(canvas.crop.zoom) / math.log(ZOOM_MAX)))
        slider.set_draw_value(False)
        slider.set_hexpand(True)
        slider.update_property([Gtk.AccessibleProperty.LABEL], ["Größe"])

        def slid(scale):
            factor = ZOOM_MAX ** scale.get_value() / canvas.crop.zoom
            if abs(factor - 1) > 0.001:
                canvas.larger(factor)
        slider.connect("value-changed", slid)
        dialog.slider = slider
        line = Gtk.Box(spacing=4, margin_start=20, margin_end=20)
        for icon, label, factor in (("zoom-out-symbolic", "Kleiner", 1 / LARGER), (None, None, None), ("zoom-in-symbolic", "Größer", LARGER)):
            if icon is None:
                line.append(slider)
                continue
            step = Gtk.Button(icon_name=icon, tooltip_text=label, css_classes=["flat", "circular"], valign=Gtk.Align.CENTER)
            step.update_property([Gtk.AccessibleProperty.LABEL], [label])
            step.connect("clicked", lambda _b, f=factor: canvas.larger(f))
            line.append(step)
        buttons = Gtk.Box(spacing=8, homogeneous=True, margin_start=20, margin_end=20, margin_bottom=20)
        away = Gtk.Button(label="Abbrechen")
        away.connect("clicked", lambda *_: dialog.close())
        done = dialog.done = Gtk.Button(label="Fertig", css_classes=["suggested-action"])
        done.connect("clicked", lambda *_: (dialog.close(), then(canvas.crop)))
        buttons.append(away)
        buttons.append(done)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        for part in (canvas, line, buttons):
            box.append(part)
        view = Adw.ToolbarView(content=box)
        view.add_top_bar(Adw.HeaderBar(show_end_title_buttons=False, show_start_title_buttons=False))
        dialog.set_child(view)
        dialog.set_default_widget(done)
        dialog.set_focus(canvas)
        dialog.connect("closed", lambda *_: setattr(self, "cut_dialog", None))
        dialog.present(self)
