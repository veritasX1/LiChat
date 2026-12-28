"""Photos in the window, like Messages on the Mac (607207cd, 4fb76dfd, c9aeff7c): picked, pasted or dropped photos lie in the
input until they are sent, each can be marked up, and a photo in a conversation opens here – not in another program.

[PhotoUI] belongs to app.Window. What the pictures themselves need is in bilder.py.
"""

import io
import math
import mimetypes
import os
import time
from dataclasses import dataclass, field, replace
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, GLib, GObject, Graphene, Gsk, Gtk  # noqa: E402

from . import bilder, klartext  # noqa: E402
from .konten import is_masto  # noqa: E402
from .account import ALBUM_MAX, ATTACHMENT_MAX, LiChatError, unb64  # noqa: E402

THUMB = 72
SMALL_PX = 640          # what the input and the options show – the photo itself is never decoded in the window's thread
COVERED_AFTER = 10      # s a pixelated photo stays open in the viewer, as in its bubble (f9e3f055)
LARGEST_ZOOM, CLICK_ZOOM = 5.0, 2.5


def is_photo(name):
    mime = mimetypes.guess_type(str(name))[0] or ""
    return mime.startswith("image/") and mime != "image/svg+xml"


@dataclass(frozen=True)
class Staged:
    """A photo waiting in the input: its bytes and how it leaves."""
    data: bytes
    name: str = "Foto.jpg"
    mime: str = "image/jpeg"
    once: bool = False
    secret: bool = False
    marked: bool = False
    as_file: bool = False       # at full size („Dateien“)
    alt: str = ""               # what is on it, in words – only over Mastodon
    small: bytes = field(default=b"", repr=False, compare=False)       # a small JPEG to show, made beside the window

    def ready(self):
        """With its small picture – takes a moment, so never in the window's thread."""
        picture = bilder.read_picture(self.data)
        picture.thumbnail((SMALL_PX, SMALL_PX))
        return replace(self, small=bilder.jpeg(picture, 85))

    def kept(self):
        """What the draft keeps of it."""
        return {k: v for k, v in vars(self).items() if k != "small" and (k != "alt" or v)}


def take_in(data, name, as_file=False):
    """A picked photo → [Staged]: GIFs and what every program reads stay as they are, HEIC and AVIF become a JPEG at once."""
    try:
        return _taken(data, name, as_file).ready()
    except bilder.PictureError as error:
        raise LiChatError(f"{name}: {error}") from None


def _taken(data, name, as_file):
    if len(data) > ATTACHMENT_MAX:
        raise LiChatError("Anhang zu groß (höchstens 100 MB)")
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return Staged(data, name, "image/gif")
    try:
        if bilder.is_heif(data):
            return Staged(bilder.jpeg(bilder.read_heif(data)), Path(name).stem + ".jpg", as_file=as_file)
        from PIL import Image
        with Image.open(io.BytesIO(data)) as image:
            mime = Image.MIME.get(image.format, "image/jpeg")
    except bilder.PictureError:
        raise
    except Exception:
        raise LiChatError(f"{name}: Dieses Foto lässt sich nicht lesen") from None
    return Staged(data, name, mime, as_file=as_file)


def texture_of(data):
    """A picture's texture. HEIC always goes through bilder.py, which looks at its size before unpacking it."""
    if bilder.is_heif(data):
        data = bilder.jpeg(bilder.read_picture(data))
    return Gdk.Texture.new_from_bytes(GLib.Bytes.new(data))


def in_size(picture, width, height):
    """[picture] over a box of the wanted size: a Gtk.Picture alone would ask for all of its pixels."""
    place = Gtk.Overlay(child=Gtk.Box(width_request=width, height_request=height))
    place.add_overlay(picture)
    return place


class PhotoUI:

    # -------------------------------------------------------------------------- into the input

    def photos_setup(self):
        """From show_main: nothing waits yet, dropping and pasting pictures."""
        from .app import Worker
        self.staged = []
        self.staged_for = None
        self.staged_keeper = getattr(self, "staged_keeper", None) or Worker()
        self.staged_keeper.do(klartext.tidy)
        self.fill_staged()

    def stage_paths(self, paths, as_file=False, cid=None):
        """Photos from the file chooser, dropped or pasted as files. [cid]: as in stage_after."""
        def read():
            found, problem = [], None
            for path in paths:
                try:
                    if path.stat().st_size > ATTACHMENT_MAX:
                        raise LiChatError("Anhang zu groß (höchstens 100 MB)")
                    found.append(take_in(path.read_bytes(), path.name, as_file))
                except LiChatError as error:
                    problem = problem or str(error)
                except OSError:
                    problem = problem or f"{path.name} lässt sich nicht lesen"
            return found, problem
        self.stage_after(read, cid)

    def stage_after(self, read, cid=None):
        """[read] works beside the window (a large HEIC takes a moment); the photos land where they were meant to. [cid]: whatever
        opened a dialog says for which conversation – „Antworten“ in a notification may have opened another one meanwhile (f134)."""
        if cid is None:
            if self.current is None or self.composing:
                self.show_notice("Erst das Gespräch beginnen, dann den Anhang schicken.")
                return
            cid = self.current
        if cid == self.current:
            self.leave_sound()              # photos go over the network

        def done(result, error):
            found, problem = result or ([], None)
            if self.account is None or cid not in self.account.chats:
                return
            if cid == self.current and not self.composing:
                most = self.most_photos(cid)
                room = max(0, most - len(self.staged))
                self.set_staged(self.staged + found[:room])
                if len(found) > room:
                    problem = problem or f"Höchstens {most} Fotos auf einmal"
                if found:
                    self.input.grab_focus()
            elif found:                 # meanwhile another conversation: they wait in theirs
                account = self.account
                self.staged_keeper.do(lambda: account.set_draft_photos(cid, (account.draft_photos(cid) + [f.kept() for f in found])[:self.most_photos(cid)]),
                                     lambda *_: self.fill_list())
                self.show_info(f"{'Das Foto wartet' if len(found) == 1 else 'Die Fotos warten'} im Gespräch „{account.title(cid)}“.", 10)
            if error or problem:
                self.show_notice(error or problem)
        from .app import Worker
        Worker.wait(read, done)

    def most_photos(self, cid):
        return self.masto.most_pictures if is_masto(cid) else ALBUM_MAX

    def set_staged(self, staged, keep=True):
        self.staged = staged
        self.fill_staged()
        self.show_mic()
        if keep and self.staged_for is not None:
            account, cid, photos = self.account, self.staged_for, [s.kept() for s in staged]
            self.staged_keeper.do(lambda: account.set_draft_photos(cid, photos), lambda *_: self.fill_list())

    def switch_staged(self, cid):
        """Another conversation shown: its waiting photos come back, the others stay with theirs (979f9b22)."""
        if cid == self.staged_for:
            return
        self.staged_for = cid
        self.set_staged([], keep=False)
        if cid is None:
            return
        account = self.account

        def read():
            found = []
            for kept in account.draft_photos(cid) if cid in account.chats else []:
                try:
                    found.append(Staged(**kept).ready())
                except bilder.PictureError:
                    continue
            return found

        def done(found, _error):
            if found and self.staged_for == cid and account is self.account:
                self.set_staged((found + self.staged)[:self.most_photos(cid)], keep=bool(self.staged))      # something came in meanwhile: keep both
        self.staged_keeper.do(read, done)

    def input_again(self):
        """The cursor stands in the input: the next Enter sends. On a waiting photo it would open it again, on its ✕ throw it away (Olaf 28.12.)."""
        if self.input.get_mapped() and self.input.get_sensitive():
            self.input.grab_focus()
        return False

    def fill_staged(self):
        strip = self.input.strip
        focus = self.get_focus()
        if focus is not None and focus.is_ancestor(strip):
            self.input_again()
        while (child := strip.get_first_child()) is not None:
            strip.remove(child)
        for index, item in enumerate(self.staged):
            strip.append(self.staged_tile(index, item))
        self.input.strip_scroll.set_visible(bool(self.staged))

    def staged_tile(self, index, item):
        try:
            face = Gtk.Picture(paintable=self.pixelated(item.small) if item.secret else texture_of(item.small),
                               content_fit=Gtk.ContentFit.COVER, can_shrink=True)
        except (GLib.Error, OSError, bilder.PictureError):
            face = Gtk.Image(icon_name="image-x-generic-symbolic", pixel_size=32)
        label = f"Foto {index + 1}" + (", Einmal-Ansicht" if item.once else "") + (", verpixelt" if item.secret else "") + (f", {item.alt}" if item.alt else "")
        button = Gtk.Button(child=in_size(face, THUMB, THUMB), css_classes=["flat", "lichat-staged"], overflow=Gtk.Overflow.HIDDEN, tooltip_text="Bearbeiten und Optionen")
        button.update_property([Gtk.AccessibleProperty.LABEL], [f"{label} – Optionen"])
        button.connect("clicked", lambda *_: self.photo_options(index))
        tile = Gtk.Overlay(child=button, valign=Gtk.Align.CENTER)
        away = Gtk.Button(icon_name="window-close-symbolic", css_classes=["circular", "lichat-staged-away"], halign=Gtk.Align.END, valign=Gtk.Align.START,
                          tooltip_text="Foto entfernen")
        away.update_property([Gtk.AccessibleProperty.LABEL], [f"{label} entfernen"])
        away.connect("clicked", lambda *_: self.set_staged([s for s in self.staged if s is not item]))
        tile.add_overlay(away)
        if item.once:
            tile.add_overlay(Gtk.Label(label="1×", css_classes=["lichat-staged-once"], halign=Gtk.Align.START, valign=Gtk.Align.END, can_target=False))
        return tile

    def photo_options(self, index):
        """A waiting photo: mark it up, one-time view, pixelate – like the sheet on the phone."""
        item, cid = self.staged[index], self.staged_for
        dialog = Adw.AlertDialog(heading="Foto")
        options = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        try:
            picture = Gtk.Picture(paintable=texture_of(item.small), can_shrink=True, content_fit=Gtk.ContentFit.CONTAIN)
            picture.set_size_request(300, 220)
            options.append(picture)
        except (GLib.Error, bilder.PictureError):
            pass
        now = [item]

        def take_over():
            """The switches into the waiting photo – once, also when „Markieren“ closes the sheet."""
            chosen = replace(now[0], alt=words.get_text().strip()) if over_there else replace(now[0], once=once.get_active(), secret=secret.get_active())
            if chosen != now[0]:
                self.swap_staged(now[0], chosen, cid)
                now[0] = chosen
            return now[0]
        edit = Gtk.Button(label="Markieren und zuschneiden …", visible=item.mime != "image/gif")
        edit.connect("clicked", lambda *_: (self.mark_up(take_over()), dialog.close()))
        options.append(edit)
        rows = Gtk.ListBox(css_classes=["boxed-list"], selection_mode=Gtk.SelectionMode.NONE)
        once = Adw.SwitchRow(title="Einmal-Ansicht", subtitle="Nach dem Ansehen weg", active=item.once)
        secret = Adw.SwitchRow(title="Verpixeln", subtitle="Erst ein Tippen zeigt es", active=item.secret)
        over_there = is_masto(cid)
        words = Adw.EntryRow(title="Bildbeschreibung", text=item.alt, max_length=self.masto.most_words if over_there else 0)
        for row in (words,) if over_there else (once, secret):
            rows.append(row)
        options.append(rows)
        if over_there:
            options.append(Gtk.Label(label="Sie hilft Menschen, die das Bild nicht sehen können.", wrap=True, xalign=0, css_classes=["lichat-subtitle"]))
        self.photo_words = words
        dialog.set_extra_child(options)
        dialog.add_response("fertig", "Fertig")
        dialog.set_default_response("fertig")
        dialog.set_close_response("fertig")
        dialog.connect("response", lambda *_: take_over())
        dialog.connect("closed", lambda *_: GLib.idle_add(self.input_again))       # after the dialog gave the focus back
        self.photo_dialog = (dialog, once, secret, edit)       # for the GUI test
        dialog.present(self)
        return dialog

    def swap_staged(self, old, new, cid):
        """[cid]: where the photo waits. With another conversation open by now it is changed there – what somebody blacked out or made a
        one-time view must never be lost without a word."""
        if self.staged_for == cid:
            at = next((i for i, s in enumerate(self.staged) if s is old), None)
            if at is None:                  # been away and back: read anew, equal but not the same
                at = next((i for i, s in enumerate(self.staged) if s == old), None)
            if at is not None:
                self.set_staged(self.staged[:at] + [new] + self.staged[at + 1:])
            return
        account = self.account

        def job():
            photos = account.draft_photos(cid) if cid in account.chats else []
            if old.kept() in photos:
                photos[photos.index(old.kept())] = new.kept()
                account.set_draft_photos(cid, photos)
        self.staged_keeper.do(job)

    def mark_up(self, item):
        """The photo opens for marking once it is read – beside the window, a large one takes a moment."""
        from .app import Worker
        cid = self.staged_for

        def opened(drawing, error):
            if drawing is None:
                self.show_notice(error)
            elif any(s is item for s in self.staged):
                self.markup = MarkupWindow(self, drawing, lambda made: self.swap_staged(item, made, cid),
                                           lambda data: replace(item, data=data, name=Path(item.name).stem + ".jpg", mime="image/jpeg", marked=True).ready())
                self.markup.connect("unmap", lambda *_: GLib.idle_add(self.input_again))
                self.markup.present()
        Worker.wait(lambda: bilder.Drawing.of(item.data), opened)

    def send_staged(self, caption):
        """Two or more ordinary photos form an album; the text belongs to the last one. All bubbles at once, then up one by one."""
        account, cid, items = self.account, self.current, self.staged
        begun, answer = account.draft(cid), self.take_reply(cid)
        self.set_staged([])

        def job():
            plain = [i for i in items if not i.once and not i.secret]
            part = account.new_album(len(plain)) if len(plain) >= 2 else None
            laid, problem, number = [], None, 0
            for place, item in enumerate(items):
                ordinary = not item.once and not item.secret
                number += ordinary
                try:
                    laid.append(account.send_attachment(
                        cid, item.data, item.name, item.mime, "datei" if item.as_file and ordinary else "bild", once=item.once, secret=item.secret,
                        album=part(number) if part and ordinary else None, defer=True, caption=caption if place == len(items) - 1 else "",
                        changed=self.upload_moved, high=self.settings["fotos_hoch"], **({} if laid else answer)))
                except (LiChatError, bilder.PictureError) as error:
                    problem = problem or error          # one photo not readable: the others still go
            if caption and begun:
                account.set_draft(cid, "")
            for message in laid:
                try:
                    account.send_queued(cid, message, changed=self.upload_moved)
                except LiChatError as error:
                    problem = problem or error
            if problem:
                raise LiChatError(str(problem))

        def done(_r, error):
            self.show_notice(error)
            self.fill_list()
            self.show_conversation()
        self.uploader.do(job, done)

    # -------------------------------------------------------------------------- dropped and pasted

    def take_picture(self, texture, cid=None):
        """A picture itself, not a file: copied in a browser, a screenshot, dragged out of a web page."""
        self.stage_after(lambda: ([take_in(bytes(texture.save_to_png_bytes().get_data()), "Foto.png")], None), cid)

    # -------------------------------------------------------------------------- looking at them

    def photos_of(self, cid, opened):
        """The photos to page through, oldest first – without one-time pictures and without pixelated ones other than the
        opened (paging must not uncover them)."""
        found = []
        for message in self.account.chats[cid]["messages"]:
            info = message.get("anhang") or {}
            if info.get("art") != "bild" or info.get("einmal") or message.get("zurueckgerufen") or message.get("geloescht"):
                continue
            if info.get("geheim") and info.get("id") != opened:
                continue
            found.append(message)
        return found

    def view_photo(self, info):
        """The viewer on this photo; False when it is in no conversation (any more)."""
        cid = next((c for c in [self.current, *self.account.chats] if c in self.account.chats
                    and any((m.get("anhang") or {}).get("id") == info.get("id") for m in self.account.chats[c]["messages"])), None)
        photos = self.photos_of(cid, info.get("id")) if cid else []
        at = next((i for i, m in enumerate(photos) if m["anhang"]["id"] == info.get("id")), None)
        if at is None:
            return False
        if getattr(self, "viewer", None) is not None:
            self.viewer.close()
        self.viewer = PhotoViewer(self, cid, photos, at)
        self.viewer.present()
        return True


# ------------------------------------------------------------------------------------------ the viewer

class ZoomPicture(Gtk.Widget):
    """A picture that fits its place, zooms about the pointer and pans – never off the screen."""

    __gsignals__ = {"zoomed": (GObject.SignalFlags.RUN_FIRST, None, ())}

    def __init__(self, page):
        super().__init__(hexpand=True, vexpand=True, overflow=Gtk.Overflow.HIDDEN)
        self.paintable, self.zoom, self.dx, self.dy = None, 1.0, 0.0, 0.0
        self.pointer = (0, 0)
        self.page, self.paged_at, self.swiped = page, 0, 0.0        # swiped: how far on the touchpad; None – this swipe has paged
        motion = Gtk.EventControllerMotion()
        motion.connect("motion", lambda _c, x, y: setattr(self, "pointer", (x, y)))
        self.add_controller(motion)
        scroll = Gtk.EventControllerScroll(flags=Gtk.EventControllerScrollFlags.BOTH_AXES)
        scroll.connect("scroll-begin", lambda *_: setattr(self, "swiped", 0.0))
        scroll.connect("scroll", self.on_scroll)
        self.add_controller(scroll)
        pinch = Gtk.GestureZoom()
        pinch.connect("begin", lambda *_: setattr(self, "pinched", self.zoom))
        pinch.connect("scale-changed", lambda g, s: self.zoom_to(self.pinched * s, *(g.get_bounding_box_center()[1:] or self.pointer)))
        self.add_controller(pinch)
        drag = Gtk.GestureDrag()
        drag.connect("drag-begin", lambda *_: setattr(self, "dragged", (self.dx, self.dy)))
        drag.connect("drag-update", lambda _g, x, y: self.pan_to(self.dragged[0] + x, self.dragged[1] + y))
        self.add_controller(drag)
        click = Gtk.GestureClick()
        click.connect("pressed", lambda _g, n, x, y: n == 2 and self.zoom_to(1.0 if self.zoom > 1.01 else CLICK_ZOOM, x, y))
        self.add_controller(click)

    def set_paintable(self, paintable):
        self.paintable = paintable
        self.queue_draw()

    def reset(self):
        self.zoom, self.dx, self.dy = 1.0, 0.0, 0.0
        self.queue_draw()
        self.emit("zoomed")

    def fitted(self):
        width, height = self.paintable.get_intrinsic_width() or 1, self.paintable.get_intrinsic_height() or 1
        scale = min(self.get_width() / width, self.get_height() / height)
        # a small picture is not blown up beyond twice its size
        scale = min(scale, 2.0)
        return width * scale, height * scale

    def zoom_to(self, zoom, x, y):
        """The spot under the pointer stays there."""
        if self.paintable is None:
            return
        zoom = min(LARGEST_ZOOM, max(1.0, zoom))
        px, py = x - self.get_width() / 2, y - self.get_height() / 2
        self.dx = (self.dx - px) * zoom / self.zoom + px
        self.dy = (self.dy - py) * zoom / self.zoom + py
        self.zoom = zoom
        self.pan_to(self.dx, self.dy)
        self.emit("zoomed")

    def pan_to(self, dx, dy):
        if self.paintable is None:
            return
        width, height = self.fitted()
        reach_x, reach_y = max(0, (width * self.zoom - self.get_width()) / 2), max(0, (height * self.zoom - self.get_height()) / 2)
        self.dx, self.dy = min(reach_x, max(-reach_x, dx)), min(reach_y, max(-reach_y, dy))
        self.queue_draw()

    def on_scroll(self, controller, dx, dy):
        if controller.get_current_event_state() & Gdk.ModifierType.CONTROL_MASK:
            self.zoom_to(self.zoom * (1.15 ** -dy), *self.pointer)
            return True
        wheel = controller.get_unit() == Gdk.ScrollUnit.WHEEL
        if self.zoom > 1.01:
            step = 40 if wheel else 1
            self.pan_to(self.dx - dx * step, self.dy - dy * step)
        elif wheel:
            now = time.monotonic()
            if (dx or dy) and now - self.paged_at > 0.2:
                self.paged_at = now
                self.page(1 if (dx or dy) > 0 else -1)
        elif self.swiped is not None:               # one swipe sideways, one photo – however long it is
            self.swiped += dx
            if abs(self.swiped) > 40:
                forward, self.swiped = self.swiped > 0, None
                self.page(1 if forward else -1)
        return True

    def do_measure(self, _orientation, _for_size):
        return 0, 0, -1, -1

    def do_snapshot(self, snapshot):
        if self.paintable is None:
            return
        width, height = (v * self.zoom for v in self.fitted())
        snapshot.translate(Graphene.Point().init((self.get_width() - width) / 2 + self.dx, (self.get_height() - height) / 2 + self.dy))
        if isinstance(self.paintable, Gdk.Texture):
            snapshot.append_scaled_texture(self.paintable, Gsk.ScalingFilter.TRILINEAR, Graphene.Rect().init(0, 0, width, height))
        else:
            self.paintable.snapshot(snapshot, width, height)


class PhotoViewer(Adw.Window):
    """c9aeff7c: a photo of the conversation big, with zoom, paging, answering, forwarding and saving."""

    def __init__(self, parent, cid, photos, at):
        width, height = parent.get_width() or 900, parent.get_height() or 700
        super().__init__(title="Foto", transient_for=parent, destroy_with_parent=True, default_width=max(720, width), default_height=max(560, height),
                         css_classes=["lichat-viewer"])
        self.parent, self.cid, self.photos, self.at = parent, cid, photos, at
        self.bytes = {}                 # attachment id → its bytes, only while the viewer is open
        self.title_line = Adw.WindowTitle()
        header = Adw.HeaderBar(title_widget=self.title_line, css_classes=["lichat-viewer-bar"])
        self.buttons = {}
        for name, icon, label, action, end in (("antworten", "mail-reply-sender-symbolic", "Antworten", self.answer, False),
                                               ("weiterleiten", "mail-forward-symbolic", "Weiterleiten …", self.forward, False),
                                               ("sichern", "document-save-symbolic", "Sichern …", self.save, True),
                                               ("kopieren", "edit-copy-symbolic", "Kopieren", self.copy, True)):
            button = Gtk.Button(icon_name=icon, tooltip_text=label)
            button.update_property([Gtk.AccessibleProperty.LABEL], [label])
            button.connect("clicked", lambda _b, act=action: act())
            (header.pack_end if end else header.pack_start)(button)
            self.buttons[name] = button
        self.picture = ZoomPicture(self.page)
        self.picture.set_focusable(True)
        stage = Gtk.Overlay(child=self.picture)
        self.back, self.on = (Gtk.Button(icon_name=icon, css_classes=["circular", "lichat-viewer-step"], tooltip_text=label, valign=Gtk.Align.CENTER,
                                         halign=side, margin_start=14, margin_end=14)
                              for icon, label, side in (("go-previous-symbolic", "Vorheriges Foto", Gtk.Align.START), ("go-next-symbolic", "Nächstes Foto", Gtk.Align.END)))
        self.back.connect("clicked", lambda *_: self.page(-1))
        self.on.connect("clicked", lambda *_: self.page(1))
        self.wait = Gtk.Label(css_classes=["lichat-viewer-note"], halign=Gtk.Align.CENTER, valign=Gtk.Align.END, margin_bottom=20, visible=False, can_target=False)
        for widget in (self.back, self.on, self.wait):
            stage.add_overlay(widget)
        self.toasts = Adw.ToastOverlay(child=stage)
        view = Adw.ToolbarView(content=self.toasts)
        view.add_top_bar(header)
        self.set_content(view)
        keys = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        keys.connect("key-pressed", self.on_key)
        self.add_controller(keys)
        self.connect("close-request", self.on_close)
        self.show_photo()
        self.picture.grab_focus()

    @property
    def message(self):
        return self.photos[self.at]

    def on_close(self, *_):
        self.bytes.clear()
        self.cover_later(False)
        if getattr(self.parent, "viewer", None) is self:
            self.parent.viewer = None
        return False

    def on_key(self, _controller, key, _code, state):
        ctrl = state & Gdk.ModifierType.CONTROL_MASK
        middle = self.picture.get_width() / 2, self.picture.get_height() / 2
        actions = {Gdk.KEY_c: self.copy, Gdk.KEY_s: self.save, Gdk.KEY_r: self.answer, Gdk.KEY_0: self.picture.reset, Gdk.KEY_w: self.close,
                   Gdk.KEY_plus: lambda: self.picture.zoom_to(self.picture.zoom * 1.4, *middle), Gdk.KEY_KP_Add: lambda: self.picture.zoom_to(self.picture.zoom * 1.4, *middle),
                   Gdk.KEY_minus: lambda: self.picture.zoom_to(self.picture.zoom / 1.4, *middle), Gdk.KEY_KP_Subtract: lambda: self.picture.zoom_to(self.picture.zoom / 1.4, *middle)} \
            if ctrl else {Gdk.KEY_Left: lambda: self.page(-1), Gdk.KEY_Right: lambda: self.page(1), Gdk.KEY_Escape: self.close}
        if key not in actions:
            return False
        actions[key]()
        return True

    def cover_later(self, on):
        """A pixelated photo does not stay open: after 10 s the viewer closes, as its bubble is covered again."""
        if getattr(self, "cover_timer", 0):
            GLib.source_remove(self.cover_timer)
        self.cover_timer = GLib.timeout_add_seconds(COVERED_AFTER, self.cover) if on else 0

    def cover(self):
        self.cover_timer = 0
        self.close()
        return False

    def page(self, step):
        if 0 <= self.at + step < len(self.photos):
            self.at += step
            self.show_photo()

    def show_photo(self):
        message, info = self.message, self.message["anhang"]
        account = self.parent.account
        mine = message.get("from") == account.username
        self.title_line.set_title("Du" if mine else account.display(message.get("from", "")))
        when = time.localtime(message.get("at", 0))
        day = "Heute" if when[:3] == time.localtime()[:3] else "Gestern" if when[:3] == time.localtime(time.time() - 86400)[:3] else time.strftime("%d.%m.%Y", when)
        self.title_line.set_subtitle(f"{day} {time.strftime('%H:%M', when)}" + (f" · {self.at + 1} von {len(self.photos)}" if len(self.photos) > 1 else ""))
        self.back.set_visible(self.at > 0)
        self.on.set_visible(self.at < len(self.photos) - 1)
        chat = account.chats.get(self.cid) or {}
        self.buttons["antworten"].set_sensitive(bool(message.get("mid")) and not chat.get("removed"))
        self.cover_later(bool(info.get("geheim")))          # pixelated only hides the preview; forwarded it stays pixelated
        self.buttons["weiterleiten"].set_sensitive(account.can_forward(message))
        kept = not (message.get("schutz") and not mine)         # f044: what the sender protected is not passed on
        self.buttons["sichern"].set_sensitive(kept)
        self.buttons["kopieren"].set_sensitive(kept)
        self.picture.reset()
        self.picture.update_property([Gtk.AccessibleProperty.LABEL], [f"Foto von {self.title_line.get_title()}"])
        try:
            self.picture.set_paintable(Gdk.Texture.new_from_bytes(GLib.Bytes.new(unb64(info["vorschau"]))))
        except (KeyError, ValueError, GLib.Error):
            self.picture.set_paintable(None)
        self.wait.set_label("Lädt …")
        self.wait.set_visible(True)

        def load():
            data = self.bytes.get(info["id"]) or account.open_attachment(info)
            return data, texture_of(data)

        def done(result, error):
            if result:
                if len(self.bytes) >= 6:
                    self.bytes.pop(next(iter(self.bytes)))
                self.bytes[info["id"]] = result[0]
            if self.photos[self.at] is not message:
                return
            self.wait.set_visible(result is None)
            if result is None:
                self.wait.set_label("Foto ließ sich nicht laden")
            elif info.get("mime") == "image/gif" and Gtk.Settings.get_default().get_property("gtk-enable-animations"):
                self.play_gif(result[0], message)
            else:
                self.picture.set_paintable(result[1])
        from .app import Worker
        Worker.wait(load, done)

    def play_gif(self, data, message):
        from gi.repository import GdkPixbuf
        try:
            loader = GdkPixbuf.PixbufLoader.new_with_type("gif")
            loader.write(data)
            loader.close()
        except GLib.Error:
            return
        animation = loader.get_animation()
        frames = animation.get_iter(None)

        def step():
            if self.get_content() is None or not self.get_visible() or self.photos[self.at] is not message:
                return False
            frames.advance(None)
            self.picture.set_paintable(Gdk.Texture.new_for_pixbuf(frames.get_pixbuf()))
            if not animation.is_static_image():
                GLib.timeout_add(max(20, frames.get_delay_time()), step)
            return False
        self.picture.set_paintable(Gdk.Texture.new_for_pixbuf(frames.get_pixbuf()))
        if not animation.is_static_image():
            GLib.timeout_add(max(20, frames.get_delay_time()), step)

    def answer(self):
        message, cid, window = self.message, self.cid, self.parent
        if not self.buttons["antworten"].get_sensitive():
            return
        self.close()
        if window.current != cid or window.composing:
            window.open_chat(cid)
        window.start_reply(message)

    def forward(self):
        message, cid, window = self.message, self.cid, self.parent
        if not self.buttons["weiterleiten"].get_sensitive():
            return
        self.close()
        window.ask_forward(cid, message)

    def with_bytes(self, action):
        info, account = self.message["anhang"], self.parent.account

        def done(data, error):
            action(data) if data else self.toasts.add_toast(Adw.Toast(title="Foto ließ sich nicht laden"))
        from .app import Worker
        Worker.wait(lambda: self.bytes.get(info["id"]) or account.open_attachment(info), done)

    def copy(self):
        if not self.buttons["kopieren"].get_sensitive():
            return

        def put(data):
            self.get_clipboard().set(GObject.Value(Gdk.Texture, texture_of(data)))         # plain set(texture) offers its subclass, which no program takes
            self.toasts.add_toast(Adw.Toast(title="Foto kopiert", timeout=2))
        self.with_bytes(put)

    def save(self):
        """Only on this click, where one chooses; it came without place and camera, it stays so."""
        if not self.buttons["sichern"].get_sensitive():
            return
        dialog = Gtk.FileDialog(title="Foto sichern", initial_name=self.message["anhang"].get("name") or "Foto.jpg")
        folder = GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_PICTURES)
        if folder and os.path.isdir(folder):
            dialog.set_initial_folder(Gio.File.new_for_path(folder))

        def chosen(d, result):
            try:
                target = d.save_finish(result)
            except GLib.Error:
                return
            if target and target.get_path():
                self.save_to(Path(target.get_path()))
        dialog.save(self, None, chosen)

    def save_to(self, path):
        def write(data):
            try:
                path.write_bytes(data)
            except OSError:
                self.toasts.add_toast(Adw.Toast(title="Sichern nicht möglich"))
                return
            self.toasts.add_toast(Adw.Toast(title="Foto gesichert", timeout=2))
        self.with_bytes(write)


# ------------------------------------------------------------------------------------------ marking up

class MarkupWindow(Adw.Window):
    """„Markieren“ before a photo leaves, like Apple's Markup: what draws stands below, what is put on the photo under „+“."""

    TOOLS = (("stift", "Stift"), ("marker", "Marker"), ("bleistift", "Bleistift"), ("radierer", "Radierer"), ("linie", "Lineal"))
    ADDED = (("text", "Text"), ("unterschrift", "Unterschrift"), ("lupe", "Lupe"), ("rechteck", "Rechteck"), ("kreis", "Kreis"), ("sprechblase", "Sprechblase"), ("pfeil", "Pfeil"),
             ("emoji", "Emoji"), ("sticker", "Sticker"))
    SIGNS = {"rechteck": "▢", "kreis": "◯", "pfeil": "↗", "emoji": "😀"}
    PENS = {"stift": 1.6, "marker": 6, "bleistift": 0.7}
    PLACING = ("text", "emoji", "sticker", "unterschrift", "lupe")          # with these, a click takes hold of what lies there
    COLOURLESS = ("emoji", "sticker", "lupe", "radierer")

    def __init__(self, parent, drawing, done, make):
        """[make]: the finished JPEG → what [done] gets, worked out beside the window."""
        self.drawing, self.make, self.parent = drawing, make, parent
        super().__init__(title="Markieren", transient_for=parent, modal=True, default_width=max(760, parent.get_width()), default_height=max(620, parent.get_height()),
                         css_classes=["lichat-viewer"])
        self.done, self.tool, self.colour = done, "stift", bilder.COLOURS[2]
        self.surface, self.surface_for = None, None         # the photo in the size it is shown – smooth under the pointer
        self.now, self.moving, self.corner = None, None, None
        self.thick, self.font = 1.0, bilder.FONTS[0][1]
        self.chosen, self.turning, self.rubbed = None, None, None        # the mark with the frame around it
        header = Adw.HeaderBar(show_start_title_buttons=False, show_end_title_buttons=False, css_classes=["lichat-viewer-bar"])
        cancel = Gtk.Button(label="Abbrechen")
        cancel.connect("clicked", lambda *_: self.close())
        header.pack_start(cancel)
        self.back = Gtk.Button(label="Rückgängig", sensitive=False)
        self.back.connect("clicked", lambda *_: self.undo())
        self.again = Gtk.Button(label="Wiederholen", sensitive=False)
        self.again.connect("clicked", lambda *_: self.redo())
        steps = Gtk.Box(spacing=6)
        steps.append(self.back)
        steps.append(self.again)
        header.set_title_widget(steps)
        self.ready = Gtk.Button(label="Fertig", css_classes=["lichat-blue"])
        self.ready.connect("clicked", lambda *_: self.finish())
        header.pack_end(self.ready)
        self.canvas = Gtk.DrawingArea(hexpand=True, vexpand=True, margin_start=12, margin_end=12, margin_top=12, margin_bottom=6)
        self.canvas.set_draw_func(self.draw)
        self.canvas.set_cursor_from_name("crosshair")
        self.canvas.update_property([Gtk.AccessibleProperty.LABEL], ["Foto zum Markieren"])
        drag = Gtk.GestureDrag()
        drag.connect("drag-begin", lambda _g, x, y: self.begin(x, y))
        drag.connect("drag-update", lambda g, x, y: self.go_on(g.get_start_point()[1] + x, g.get_start_point()[2] + y))
        drag.connect("drag-end", lambda g, x, y: self.end(g.get_start_point()[1] + x, g.get_start_point()[2] + y))
        self.canvas.add_controller(drag)
        self.colours = Gtk.Box(spacing=12, halign=Gtk.Align.CENTER)
        self.colour_buttons = []
        for colour, name in zip(bilder.COLOURS, bilder.COLOUR_NAMES):
            dot = Gtk.DrawingArea(content_width=26, content_height=26)
            dot.set_draw_func(self.draw_dot, colour)
            button = Gtk.ToggleButton(child=dot, css_classes=["flat", "circular", "lichat-markup-colour"], tooltip_text=name, active=colour == self.colour)
            button.update_property([Gtk.AccessibleProperty.LABEL], [name])
            if self.colour_buttons:
                button.set_group(self.colour_buttons[0])
            button.connect("toggled", lambda b, c=colour: b.get_active() and self.take_colour(c))
            self.colour_buttons.append(button)
            self.colours.append(button)
        self.any_colour = Gtk.ColorDialogButton(dialog=Gtk.ColorDialog(title="Farbe wählen", with_alpha=False), tooltip_text="Andere Farbe", valign=Gtk.Align.CENTER)
        self.any_colour.update_property([Gtk.AccessibleProperty.LABEL], ["Andere Farbe"])
        self.any_colour.connect("notify::rgba", lambda b, _p: self.other_colour(b.get_rgba()))
        self.colours.append(self.any_colour)
        self.widths = self.few(bilder.WIDTHS, "Mittel", lambda value: setattr(self, "thick", value))
        self.fonts = self.few(bilder.FONTS, "Schlicht", self.other_font)
        for box in (self.widths, self.fonts):
            box.set_margin_start(12)
            self.colours.append(box)
        self.fonts.set_visible(False)
        tools = Gtk.Box(spacing=6, halign=Gtk.Align.CENTER)
        self.tool_buttons = {}
        added = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.plus = Gtk.MenuButton(label="+", css_classes=["lichat-markup-plus"], direction=Gtk.ArrowType.UP, always_show_arrow=False, tooltip_text="Hinzufügen",
                                   popover=Gtk.Popover(child=added))
        self.plus.update_property([Gtk.AccessibleProperty.LABEL], ["Hinzufügen"])
        for key, label in (*self.TOOLS, *self.ADDED, ("zuschneiden", "Zuschneiden")):
            below = (key, label) in self.ADDED
            button = Gtk.ToggleButton(label=f"{self.SIGNS[key]}  {label}" if key in self.SIGNS else label, css_classes=["flat"] if below else ["lichat-markup-tool"], active=key == self.tool)
            button.update_property([Gtk.AccessibleProperty.LABEL], [label])
            if below:
                button.get_child().set_xalign(0)
                button.connect("clicked", lambda *_: self.plus.popdown())
            if self.tool_buttons:
                button.set_group(self.tool_buttons["stift"])
            button.connect("toggled", lambda b, k=key: b.get_active() and self.choose(k))
            self.tool_buttons[key] = button
            (added if below else tools).append(button)
            if key == "linie":
                tools.append(self.plus)
        turn = Gtk.Button(label="Drehen", css_classes=["lichat-markup-tool"])
        turn.connect("clicked", lambda *_: self.turn())
        tools.append(turn)
        bottom = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_bottom=12, margin_top=4)
        # cropping: free or in a fixed shape, in the place of the colours
        self.shapes = Gtk.Box(spacing=6, halign=Gtk.Align.CENTER)
        self.shape_buttons = {}
        for label, shape in bilder.CROP_SHAPES:
            button = Gtk.ToggleButton(label=label, css_classes=["lichat-markup-tool"], active=shape is None)
            if self.shape_buttons:
                button.set_group(self.shape_buttons["Frei"])
            button.connect("toggled", lambda b, s=shape: b.get_active() and (self.drawing.begin_crop(s), self.changed()))
            self.shape_buttons[label] = button
            self.shapes.append(button)
        self.choices = Gtk.Stack(vhomogeneous=True)
        self.choices.add_named(self.colours, "farben")
        self.choices.add_named(self.shapes, "formate")
        self.choices.add_named(Gtk.Box(), "nichts")
        bottom.append(self.choices)
        bottom.append(tools)
        view = Adw.ToolbarView(content=self.canvas)
        view.add_top_bar(header)
        view.add_bottom_bar(bottom)
        self.set_content(view)
        keys = Gtk.EventControllerKey()
        keys.connect("key-pressed", self.on_key)
        self.add_controller(keys)
        self.connect("close-request", self.on_close)

    def on_close(self, *_):
        if getattr(self.parent, "markup", None) is self:
            self.parent.markup = None
        return False

    @staticmethod
    def few(entries, usual, take):
        """Some buttons side by side, one of them chosen."""
        box, first = Gtk.Box(css_classes=["linked"], valign=Gtk.Align.CENTER), None
        for label, value in entries:
            button = Gtk.ToggleButton(label=label, css_classes=["lichat-markup-few"], active=label == usual)
            if first is None:
                first = button
            else:
                button.set_group(first)
            button.connect("toggled", lambda b, v=value: b.get_active() and take(v))
            box.append(button)
        return box

    def other_colour(self, rgba):
        for button in self.colour_buttons:
            button.set_active(False)
        self.take_colour(tuple(round(255 * v) for v in (rgba.red, rgba.green, rgba.blue)))

    def take_colour(self, colour):
        self.colour = colour
        self.alter(colour=colour)

    def alter(self, **what):
        """The one with the frame gets it, too."""
        mark = self.chosen_mark()
        if mark is not None and all(hasattr(mark, name) for name in what):
            self.drawing.begin_move()
            index = self.index_of(mark)
            self.chosen = replace(mark, **what)
            self.drawing.marks = [*self.drawing.marks[:index], self.chosen, *self.drawing.marks[index + 1:]]
            self.changed()

    def other_font(self, font):
        self.font = font
        self.alter(font=font)

    # --- the picture on the screen

    def frame(self):
        width, height = self.canvas.get_width() or 1, self.canvas.get_height() or 1
        picture = self.drawing.picture
        scale = min(width / picture.width, height / picture.height)
        return scale, (width - picture.width * scale) / 2, (height - picture.height * scale) / 2

    def to_picture(self, x, y):
        scale, left, top = self.frame()
        return (x - left) / scale, (y - top) / scale

    @staticmethod
    def draw_dot(_area, cr, width, height, colour):
        cr.arc(width / 2, height / 2, width / 2 - 1.5, 0, 6.2832)
        cr.set_source_rgb(*(c / 255 for c in colour))
        cr.fill_preserve()
        cr.set_source_rgba(1, 1, 1, 0.5)
        cr.set_line_width(1)
        cr.stroke()

    def draw(self, _area, cr, _width, _height):
        picture = self.drawing.picture
        scale, left, top = self.frame()
        sharp = min(1.0, scale * self.canvas.get_scale_factor())
        size = max(1, round(picture.width * sharp)), max(1, round(picture.height * sharp))
        if self.surface_for is None or self.surface_for[0] is not picture or self.surface_for[1] != size:
            self.surface = bilder.surface_of(picture if size == picture.size else picture.resize(size, reducing_gap=2.0))
            self.surface_for = picture, size
        cr.translate(left, top)
        cr.scale(scale, scale)
        cr.rectangle(0, 0, picture.width, picture.height)
        cr.clip()
        cr.save()
        cr.scale(picture.width / size[0], picture.height / size[1])
        cr.set_source_surface(self.surface, 0, 0)
        cr.paint()
        cr.restore()
        bilder.paint_marks(cr, self.drawing.marks + ([self.now] if self.now else []), picture)
        if self.chosen_mark() is not None:
            cr.reset_clip()                          # the handle may lie beside the photo
            mark = self.chosen_mark()
            wide, high = bilder.half(mark)
            cr.save()
            cr.translate(*mark.at)
            cr.rotate(mark.angle)
            for colour, line in (((0, 0, 0, 0.5), 3), ((1, 1, 1, 1), 1.5)):
                cr.set_source_rgba(*colour)
                cr.set_line_width(line / scale)
                cr.rectangle(-wide, -high, 2 * wide, 2 * high)
                cr.stroke()
            cr.arc(wide, high, 8 / scale, 0, 6.2832)
            cr.set_source_rgb(0, 0.48, 1)
            cr.fill_preserve()
            cr.set_source_rgb(1, 1, 1)
            cr.set_line_width(2 / scale)
            cr.stroke()
            cr.restore()
        if self.drawing.crop:
            a, b, c, d = self.drawing.crop
            cr.set_source_rgba(0, 0, 0, 0.6)
            cr.set_fill_rule(1)
            cr.rectangle(0, 0, picture.width, picture.height)
            cr.rectangle(a, b, c - a, d - b)
            cr.fill()
            cr.reset_clip()
            cr.set_source_rgb(1, 1, 1)
            cr.set_line_width(2 / scale)
            cr.rectangle(a, b, c - a, d - b)
            cr.stroke()
            cr.set_line_width(5 / scale)
            arm = 18 / scale
            for x, y, sx, sy in ((a, b, 1, 1), (c, b, -1, 1), (a, d, 1, -1), (c, d, -1, -1)):
                cr.move_to(x + arm * sx, y)
                cr.line_to(x, y)
                cr.line_to(x, y + arm * sy)
                cr.stroke()

    def changed(self):
        self.back.set_sensitive(bool(self.drawing.before) or self.drawing.crop is not None)
        self.again.set_sensitive(bool(self.drawing.after))
        self.canvas.queue_draw()

    # --- what was put on the photo

    def chosen_mark(self):
        """The one with the frame; None once it is gone."""
        return self.chosen if any(m is self.chosen for m in self.drawing.marks) else None

    def handle(self):
        """Where the round handle is on the screen."""
        mark = self.chosen_mark()
        if mark is None:
            return None
        (wide, high), (scale, left, top) = bilder.half(mark), self.frame()
        cos, sin = math.cos(mark.angle), math.sin(mark.angle)
        return left + (mark.at[0] + wide * cos - high * sin) * scale, top + (mark.at[1] + wide * sin + high * cos) * scale

    def put(self, mark):
        """New on the photo, with the frame: it can be moved, made larger and turned at once."""
        self.drawing.add(mark)
        self.chosen = self.drawing.marks[-1] if self.tool in self.PLACING else None
        self.changed()

    def index_of(self, mark):
        return next((i for i, m in enumerate(self.drawing.marks) if m is mark), None)

    # --- the pointer

    def begin(self, x, y):
        self.turning = self.rubbed = None
        handle = self.handle()
        if handle and math.hypot(handle[0] - x, handle[1] - y) < 18:
            mark, point = self.chosen_mark(), self.to_picture(x, y)
            self.start, self.now, self.moving, self.corner, self.moved = (x, y), None, None, None, False
            self.turning = mark.size, mark.angle, math.hypot(point[0] - mark.at[0], point[1] - mark.at[1]) or 1, math.atan2(point[1] - mark.at[1], point[0] - mark.at[0])
            return
        self.start = (x, y)
        point = self.to_picture(x, y)
        unit = self.drawing.unit
        self.now = self.moving = self.corner = None
        if self.tool in self.PENS:
            self.now = bilder.Stroke([point], self.colour, unit * self.PENS[self.tool] * self.thick, self.tool == "marker", self.tool == "bleistift")
        elif self.tool == "radierer":
            self.rubbed = self.drawing.rub(*point)
        elif self.tool in ("rechteck", "kreis", "pfeil", "linie", "sprechblase"):
            self.now = bilder.Shape(self.tool, point, point, self.colour, unit * self.thick)
        elif self.tool in self.PLACING:
            self.moving, self.last, self.moved, had = self.drawing.movable(*point), point, False, self.chosen_mark() is not None
            self.chosen = self.drawing.marks[self.moving] if self.moving is not None else None
            self.let_go = had and self.chosen is None           # a click beside it only takes the frame away
        else:
            self.corner = self.drawing.crop_corner(*point)
        self.canvas.queue_draw()

    def go_on(self, x, y):
        point = self.to_picture(x, y)
        if isinstance(self.now, bilder.Stroke):
            self.now.points.append(point)
        elif isinstance(self.now, bilder.Shape):
            self.now.b = bilder.straight(self.now.a, point) if self.tool == "linie" else point
        elif self.rubbed is not None:
            self.rubbed = self.drawing.rub(*point, first=not self.rubbed) or self.rubbed
        elif self.turning is not None:
            if not self.moved:
                self.drawing.begin_move()
                self.moved = True
            (size, angle, far, before), mark, index = self.turning, self.chosen, self.index_of(self.chosen)
            dx, dy = point[0] - mark.at[0], point[1] - mark.at[1]
            turned = angle + math.atan2(dy, dx) - before
            level = round(turned / (math.pi / 2)) * math.pi / 2
            self.drawing.reshape(index, size * math.hypot(dx, dy) / far, level if abs(turned - level) < 0.06 else turned)
            self.chosen = self.drawing.marks[index]
        elif self.moving is not None:
            if not self.moved:
                if abs(x - self.start[0]) + abs(y - self.start[1]) < 6:
                    return
                self.drawing.begin_move()
                self.moved = True
            self.drawing.move(self.moving, point[0] - self.last[0], point[1] - self.last[1])
            self.chosen = self.drawing.marks[self.moving]
            self.last = point
        elif self.corner is not None:
            self.drawing.drag_crop(self.corner, *point)
        self.canvas.queue_draw()

    def end(self, x, y):
        self.go_on(x, y)
        here = abs(x - self.start[0]) + abs(y - self.start[1]) < 6
        if self.now is not None and not (isinstance(self.now, bilder.Shape) and here):
            self.drawing.add(self.now)
        elif self.tool in self.PLACING and here and self.turning is None and self.moving is None and not self.let_go:
            self.ask(x, y)
        self.now = self.moving = self.corner = self.turning = self.rubbed = None
        self.changed()

    # --- the tools

    def choose(self, tool):
        if self.tool == "zuschneiden" and tool != "zuschneiden":
            self.drawing.apply_crop()
        self.tool, self.chosen = tool, None
        below = tool in dict(self.ADDED)
        self.plus.set_label(f"+ {dict(self.ADDED)[tool]}" if below else "+")
        (self.plus.add_css_class if below else self.plus.remove_css_class)("lichat-markup-on")
        self.canvas.set_cursor_from_name("default" if tool in self.PLACING else "crosshair")
        self.fonts.set_visible(tool == "text")
        self.widths.set_visible(tool not in self.PLACING)
        if tool == "zuschneiden":
            self.shape_buttons["Frei"].set_active(True)
            self.drawing.begin_crop()
        self.choices.set_visible_child_name({"zuschneiden": "formate", **{t: "nichts" for t in self.COLOURLESS}}.get(tool, "farben"))
        self.changed()
        if tool in ("unterschrift", "lupe", "sticker") and self.get_mapped():
            self.ask(self.canvas.get_width() / 2, self.canvas.get_height() / 2)       # into the middle, from there it can be moved

    def ask(self, x, y):
        at = self.to_picture(x, y)
        if self.tool == "text":
            self.ask_text(at)
        elif self.tool == "emoji":
            self.ask_emoji(x, y)
        elif self.tool == "sticker":
            self.ask_sticker(at)
        elif self.tool == "unterschrift":
            self.ask_signature(at)
        else:
            self.put(bilder.Lens(at, self.drawing.unit * 50))

    def ask_signature(self, at):
        """Written with the pointer in a field of its own; kept nowhere."""
        strokes = []
        field = Gtk.DrawingArea(content_width=420, content_height=170, css_classes=["lichat-markup-paper"])
        field.update_property([Gtk.AccessibleProperty.LABEL], ["Feld für die Unterschrift"])

        def draw(_area, cr, _w, _h):
            bilder.paint_marks(cr, [bilder.Stroke(s, self.colour if sum(self.colour) < 600 else (0, 0, 0), 3) for s in strokes])
        field.set_draw_func(draw)
        drag = Gtk.GestureDrag()
        drag.connect("drag-begin", lambda _g, x, y: (strokes.append([(x, y)]), field.queue_draw()))
        drag.connect("drag-update", lambda g, x, y: (strokes[-1].append((g.get_start_point()[1] + x, g.get_start_point()[2] + y)), field.queue_draw()))
        field.add_controller(drag)
        dialog = Adw.AlertDialog(heading="Unterschrift", body="Schreib mit der Maus oder dem Finger. LiChat speichert die Unterschrift nicht.", extra_child=field)
        dialog.add_response("abbrechen", "Abbrechen")
        dialog.add_response("ok", "Hinzufügen")
        dialog.set_response_appearance("ok", Adw.ResponseAppearance.SUGGESTED)
        dialog.set_close_response("abbrechen")

        def answered(_d, answer):
            mark = answer == "ok" and bilder.signature(strokes, at, self.colour, self.drawing.unit * 26)
            if mark:
                self.put(mark)
        dialog.connect("response", answered)
        self.signature_dialog = (dialog, strokes)          # for the GUI test
        dialog.present(self)

    def ask_sticker(self, at):
        """The own ones and the packs, as they lie in the drawer; a moving one stands still on a photo."""
        from PIL import Image
        from .app import Worker
        from .sticker_view import THUMB, spoken, still_frame
        parent, store = self.parent, self.parent.account.stickers
        grid = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=5, min_children_per_line=5, homogeneous=True, row_spacing=4, column_spacing=4,
                           margin_start=12, margin_end=12, margin_top=4, margin_bottom=12, valign=Gtk.Align.START)
        view = Adw.ToolbarView()
        view.add_top_bar(Adw.HeaderBar())
        dialog = Adw.Dialog(title="Sticker auf dem Foto", child=view, content_width=440, content_height=420)
        seen, missing = set(), []

        def placed(sid, mime):
            def there(frame, _error):
                if frame is None:
                    parent.show_notice("Dieser Sticker lässt sich nicht auf ein Foto setzen.")
                else:
                    self.put(bilder.Sticker(Image.frombytes("RGBA", frame[1:3], frame[0]), at, self.drawing.unit * 45))
            dialog.close()
            Worker.wait(lambda: still_frame(store.data(sid), mime, 512), there)
        for _key, _title, entries in parent.drawer_pages():
            for entry, pack in entries:
                sid = entry["id"]
                if sid in seen:
                    continue
                seen.add(sid)
                cell = Gtk.Overlay(child=parent.thumb_widget(parent.sticker_thumbs[sid], entry) if sid in parent.sticker_thumbs else Gtk.Box(width_request=THUMB, height_request=THUMB))
                if sid not in parent.sticker_thumbs:
                    missing.append((sid, entry.get("mime"), cell, entry))
                button = Gtk.Button(child=cell, css_classes=["flat", "lichat-sticker-cell"], tooltip_text=entry.get("name") or entry.get("emoji") or None)
                button.update_property([Gtk.AccessibleProperty.LABEL], [spoken(entry.get("emoji", ""), entry.get("name", ""), (pack or {}).get("name", ""))])
                button.connect("clicked", lambda _b, s=sid, m=entry.get("mime"): placed(s, m))
                grid.append(button)
        view.set_content(Gtk.ScrolledWindow(child=grid, hscrollbar_policy=Gtk.PolicyType.NEVER) if seen else
                         Gtk.Label(label="Noch keine Sticker.\nIm Gespräch unter „+“ kannst du welche anlegen.", justify=Gtk.Justification.CENTER, wrap=True, css_classes=["lichat-sticker-empty"]))
        if missing:
            parent.load_thumbs(missing)
        self.sticker_dialog = (dialog, grid)               # for the GUI test
        dialog.present(self)

    def turn(self):
        self.drawing.turn()
        if self.tool == "zuschneiden":
            self.shape_buttons["Frei"].set_active(True)
            self.drawing.begin_crop()
        self.changed()

    def undo(self):
        self.drawing.undo()
        self.drawing.crop = None
        if self.tool == "zuschneiden":
            self.tool_buttons["stift"].set_active(True)
        self.changed()

    def redo(self):
        if self.tool == "zuschneiden":
            self.tool_buttons["stift"].set_active(True)
        self.drawing.redo()
        self.changed()

    def ask_text(self, at):
        entry = Gtk.Entry(placeholder_text="Text", activates_default=True)
        dialog = Adw.AlertDialog(heading="Text auf dem Foto", extra_child=entry)
        dialog.add_response("abbrechen", "Abbrechen")
        dialog.add_response("ok", "Hinzufügen")
        dialog.set_response_appearance("ok", Adw.ResponseAppearance.SUGGESTED)
        dialog.set_default_response("ok")
        dialog.set_close_response("abbrechen")

        def answered(_d, answer):
            if answer == "ok" and entry.get_text().strip():
                self.put(bilder.Text(entry.get_text().strip(), at, self.colour, self.drawing.unit * 9 * max(1, self.thick), font=self.font))
        dialog.connect("response", answered)
        self.text_dialog = (dialog, entry)          # for the GUI test
        dialog.present(self)
        entry.grab_focus()

    def ask_emoji(self, x, y):
        at = self.to_picture(x, y)
        chooser = Gtk.EmojiChooser()
        chooser.set_parent(self.canvas)
        place = Gdk.Rectangle()
        place.x, place.y, place.width, place.height = int(x), int(y), 1, 1
        chooser.set_pointing_to(place)

        def picked(_c, emoji):
            self.put(bilder.Emoji(emoji, at, self.drawing.unit * 22))
        chooser.connect("emoji-picked", picked)
        chooser.connect("closed", lambda c: GLib.idle_add(lambda: c.unparent() and False))
        self.emoji_chooser = chooser                # for the GUI test
        chooser.popup()

    def on_key(self, _controller, key, _code, state):
        if self.get_visible_dialog() is not None:
            return False            # Esc closes the question, not the whole drawing
        if key in (Gdk.KEY_Delete, Gdk.KEY_BackSpace) and self.chosen_mark() is not None:
            self.drawing.remove(self.index_of(self.chosen))
            self.changed()
        elif key == Gdk.KEY_Escape:
            self.close()
        elif key in (Gdk.KEY_z, Gdk.KEY_Z) and state & Gdk.ModifierType.CONTROL_MASK:
            self.redo() if state & Gdk.ModifierType.SHIFT_MASK else self.undo()
        else:
            return False
        return True

    def finish(self):
        from .app import Worker
        self.ready.set_sensitive(False)
        self.get_content().set_sensitive(False)

        def finished(made, error):
            if made is None:
                self.get_content().set_sensitive(True)
                self.ready.set_sensitive(True)
                self.parent.show_notice(error)
                return
            self.done(made)
            self.close()
        Worker.wait(lambda: self.make(self.drawing.finish()), finished)
