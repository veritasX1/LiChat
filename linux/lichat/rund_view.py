"""Making a round video message (f097, ba78f4f4): oneself in a circle, ● and ■, see it first, then send. The camera is on only while this is open."""

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib, Gtk  # noqa: E402

from . import klartext, recorder, rund  # noqa: E402
from .photo_view import in_size  # noqa: E402
from .player import Player  # noqa: E402
from .sticker_view import wait  # noqa: E402

SIZE = 280


class RoundMaker:
    """The dialog. state: „bereit“, „nimmt auf“, „arbeitet“, „fertig“."""

    def __init__(self, window, cid):
        self.window, self.cid, self.made, self.media, self.path, self.timer, self.closed = window, cid, None, None, None, 0, False
        self.state = "bereit"
        self.picture = Gtk.Picture(can_shrink=True, content_fit=Gtk.ContentFit.COVER)
        circle = Gtk.Overlay(child=in_size(self.picture, SIZE, SIZE), css_classes=["lichat-round"], overflow=Gtk.Overflow.HIDDEN, halign=Gtk.Align.CENTER)
        self.line = Gtk.Label(css_classes=["lichat-subtitle"], wrap=True, justify=Gtk.Justification.CENTER)
        self.main, self.again = Gtk.Button(css_classes=["pill"]), Gtk.Button(label="Neu aufnehmen", css_classes=["pill"])
        self.play = Gtk.Button(css_classes=["circular"], valign=Gtk.Align.CENTER)
        self.main.connect("clicked", lambda *_: self.pressed())
        self.again.connect("clicked", lambda *_: self.ready())
        self.play.connect("clicked", lambda *_: self.see())
        buttons = Gtk.Box(spacing=10, halign=Gtk.Align.CENTER)
        for button in (self.again, self.play, self.main):
            buttons.append(button)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16, margin_start=24, margin_end=24, margin_top=6, margin_bottom=24)
        for child in (circle, self.line, buttons):
            box.append(child)
        page = Adw.ToolbarView(content=box)
        page.add_top_bar(Adw.HeaderBar(title_widget=Adw.WindowTitle(title="Videonachricht", subtitle=f"Für {window.account.title(cid)}")))
        self.dialog = Adw.Dialog(title="Videonachricht", child=page)
        self.dialog.connect("closed", lambda *_: self.over())
        self.camera = rund.Camera(self.picture.set_paintable, self.no_camera)
        self.dialog.present(window)
        self.ready()

    def show(self, state, line):
        self.state = state
        self.line.set_label(line)
        done = state == "fertig"
        self.again.set_visible(done)
        self.play.set_visible(done)
        self.main.set_sensitive(state != "arbeitet")
        self.main.set_label({"bereit": "Aufnehmen", "nimmt auf": "Beenden"}.get(state, "Senden"))
        self.main.remove_css_class("suggested-action")
        self.main.remove_css_class("destructive-action")
        self.main.add_css_class("destructive-action" if state == "nimmt auf" else "suggested-action")

    def ready(self):
        self.forget()
        self.show("bereit", f"Höchstens {rund.LONGEST} Sekunden. Das Mikrofon hört erst mit, wenn du aufnimmst.")
        self.dark = self.window.screen_locked
        if not self.dark and not self.camera.look():
            self.no_camera()

    def screen(self, locked):
        """Nobody sits before a locked screen: a recording ends and waits here, camera and microphone are off until it is unlocked."""
        if locked and self.camera.recording and self.camera.seconds >= 1:
            self.finish()
        elif locked and self.camera.pipeline is not None:
            self.camera.drop()
            self.picture.set_paintable(None)
            self.show("bereit", "")
            self.dark = True
        elif not locked and self.dark:
            self.ready()

    def no_camera(self):
        self.show("bereit", rund.NO_CAMERA)
        self.main.set_sensitive(False)

    def pressed(self):
        if self.state == "bereit":
            try:
                good = self.camera.record()
            except rund.LiChatError as error:
                self.show("bereit", str(error))
                return
            if not good:
                self.no_camera()
                return
            self.show("nimmt auf", "0:00")
            self.timer = GLib.timeout_add(200, self.tick)
        elif self.state == "nimmt auf":
            self.finish()
        elif self.state == "fertig":
            self.send()

    def tick(self):
        if self.state != "nimmt auf":
            self.timer = 0
            return False
        seconds = self.camera.seconds
        self.line.set_label(f"{int(seconds) // 60}:{int(seconds) % 60:02d}{self.too_loud()}")
        if seconds >= rund.LONGEST:
            self.timer = 0
            self.finish()
            return False
        return True

    def too_loud(self):
        return f"\n{recorder.TOO_LOUD}" if self.camera.overload.found else ""

    def finish(self):
        if self.camera.seconds < 1:
            return                  # a double click on the button
        raw = self.camera.stop()
        self.show("arbeitet", "Einen Moment …")

        def job():
            result = rund.made(raw)
            path = klartext.private(len(result[0])) / "rund-ansehen.mp4"
            path.write_bytes(result[0])
            return result, path

        def done(result, error):
            if result is None:
                if not self.closed:
                    self.ready()
                    self.line.set_label(error)
                    self.window.offer(error)
                return
            self.made, self.path = result
            if self.closed:
                self.forget()
                return
            seconds = round(self.made[1])
            self.show("fertig", f"{seconds // 60}:{seconds % 60:02d}{self.too_loud()}")
            self.see(start=False)
        wait(job, done)

    def see(self, start=True):
        """▶ and ⏸ before sending."""
        if self.media is None:
            self.media = Player(self.path, on_picture=self.picture.set_paintable, on_ended=lambda: GLib.idle_add(self.at_the_end))
        if start:
            self.media.set_playing(not self.media.get_playing())
        self.sign()

    def at_the_end(self):
        if self.media is not None:
            self.media.set_playing(False)
            self.media.seek(0)
            self.sign()
        return False

    def sign(self):
        on = self.media is not None and self.media.get_playing()
        self.play.set_icon_name("media-playback-pause-symbolic" if on else "media-playback-start-symbolic")
        self.play.set_tooltip_text("Anhalten" if on else "Ansehen")

    def send(self):
        window, cid, (data, seconds, still), account = self.window, self.cid, self.made, self.window.account
        answer = window.take_reply(cid)

        def done(_result, error):
            window.show_notice(error)
            window.fill_list()
            window.show_conversation()
        window.keep_and_send(cid, lambda: account.send_attachment(cid, data, "Videonachricht.mp4", "video/mp4", "video", duration=seconds, preview=still, round_=True,
                                                                  changed=window.upload_moved, defer=True, **answer), done, attachment=True)
        self.dialog.close()

    def forget(self):
        self.made = None
        if self.media is not None:
            self.media.close()
            self.media = None
        if self.path is not None:
            self.path.unlink(missing_ok=True)
            self.path = None

    def over(self):
        """Closed, however: camera and microphone off, nothing readable stays."""
        self.closed = True
        self.camera.drop()
        self.forget()
        self.window.round_maker = None


class RoundUI:
    """Mixed into app.Window."""

    round_maker = None

    def make_round(self):
        if self.current is not None and self.round_maker is None and self.photo_maker is None and not self.recorder_running() and not self.phone_holds_mic():
            self.pause_voice()
            self.round_maker = RoundMaker(self, self.current)
