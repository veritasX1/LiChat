"""Voice calls in the window (1ce3a760), the twin of AnrufUi.kt: the receiver on top of a conversation of two, the call in a little window of its own,
ringing with a sound and a notification – also while LiChat is closed – and the grey line in the history. What a call does is in telefon.py;
that and all the sound (GStreamer) is only loaded with the first call.

The little window and the open microphone belong together: closing it hangs up."""
import re
import threading
from array import array
from functools import lru_cache
from math import exp, pi, sin

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gio, GLib, Gtk, Pango  # noqa: E402

from .account import missed  # noqa: E402 – first: anrufe.py is a part of it
from .anrufe import lasted  # noqa: E402
from .status import running  # noqa: E402
from .update_view import Command  # noqa: E402

NOTE = "lichat-anruf"
NOT_NOW = "Das geht nicht, während du telefonierst."
RINGS_S = 3.0                      # from one ring to the next
NEEDED = "gir1.2-gst-plugins-bad-1.0 gstreamer1.0-nice gstreamer1.0-plugins-bad gstreamer1.0-plugins-good"


@lru_cache(1)
def ring_tone():
    """Two soft strokes, made here – no file, nobody's melody."""
    rate, out = 48000, array("h", bytes(2 * int(48000 * 1.3)))
    for begin, tone in ((0.0, 659.3), (0.18, 880.0), (0.6, 659.3), (0.78, 880.0)):
        for i in range(int(rate * 0.5)):
            t, at = i / rate, int(begin * rate) + i
            if at < len(out):
                out[at] = max(-32000, min(32000, out[at] + int(8500 * min(1, t / 0.006) * exp(-7 * t) * (sin(2 * pi * tone * t) + 0.25 * sin(4 * pi * tone * t)))))
    return out.tobytes()


def quiet_wanted():
    """„Nicht stören“ of GNOME: the notification waits in the list, and nothing rings."""
    source = Gio.SettingsSchemaSource.get_default()
    schema = source and source.lookup("org.gnome.desktop.notifications", True)
    return bool(schema and schema.has_key("show-banners") and not Gio.Settings.new("org.gnome.desktop.notifications").get_boolean("show-banners"))


def says(call):
    """How it stands, in words; while we talk the time."""
    return lasted(max(0, running() - call.since)) if call.phase == "spricht" else call.said


class Round(Gtk.Button):
    """A round button with its word below, both to press."""

    def __init__(self, icon, label, look, pressed):
        self.sign = Gtk.Image(icon_name=icon, pixel_size=26, css_classes=["lichat-call-round", look], halign=Gtk.Align.CENTER)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        box.append(self.sign)
        box.append(Gtk.Label(label=label))
        super().__init__(child=box, css_classes=["flat", "lichat-call-button"], valign=Gtk.Align.START)
        self.update_property([Gtk.AccessibleProperty.LABEL], [label])
        self.connect("clicked", lambda *_: pressed())


class CallWindow(Adw.Window):
    def __init__(self, main):
        super().__init__(title="Sprachanruf", default_width=340, default_height=540, resizable=False, application=main.get_application())
        self.add_css_class("lichat-call")
        self.main, self.call, self.timer = main, None, 0
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        bar = Adw.HeaderBar(css_classes=["flat"], title_widget=Gtk.Box())
        box.append(bar)
        self.who = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, vexpand=True, margin_start=20, margin_end=20, focusable=True, css_classes=["lichat-call-who"])
        self.face = Gtk.Box(halign=Gtk.Align.CENTER, margin_top=8, margin_bottom=10)
        self.name = Gtk.Label(css_classes=["lichat-call-name"], wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR, justify=Gtk.Justification.CENTER, lines=3, ellipsize=Pango.EllipsizeMode.END)
        self.state = Gtk.Label(css_classes=["lichat-call-state"], wrap=True, justify=Gtk.Justification.CENTER, max_width_chars=30, accessible_role=Gtk.AccessibleRole.STATUS)
        self.safe = Gtk.Box(spacing=5, halign=Gtk.Align.CENTER, css_classes=["lichat-call-safe"])
        self.safe.append(Gtk.Image(icon_name="changes-prevent-symbolic", pixel_size=12))
        self.safe.append(Gtk.Label(label="Ende-zu-Ende-verschlüsselt"))
        for part in (self.face, self.name, self.state, self.safe):
            self.who.append(part)
        box.append(self.who)
        self.buttons = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=22, margin_start=20, margin_end=20, margin_bottom=26, valign=Gtk.Align.END)
        box.append(self.buttons)
        self.set_content(box)
        self.drawn = None
        self.connect("close-request", self.on_close)

    def on_close(self, *_):
        """No open microphone without a window: closing is hanging up."""
        phone = self.main.telefon
        if self.call is not None:
            phone.away() if self.call.phase == "vorbei" else phone.hang_up()
        self.set_visible(False)
        return True

    def show_call(self, call):
        before, self.call = self.call, call
        if call is None:
            self.stop_clock()
            self.set_visible(False)
            self.drawn = None
            return
        from .app import avatar
        account = self.main.phone_account
        if before is None or before.chat != call.chat or before.name != call.name:
            while child := self.face.get_first_child():
                self.face.remove(child)
            partner = account.phone_partner(call.chat)
            face = avatar(call.name, 104, account.picture(partner) if partner else None)
            face.add_css_class("lichat-call-face")
            self.face.append(face)
            self.name.set_label(call.name)
        self.state.set_label(says(call))
        self.safe.set_visible(call.phase in ("verbindet", "spricht", "weg"))
        look = ("klingelt", "vorbei", "an")[0 if call.phase == "klingelt" else 1 if call.phase == "vorbei" else 2], call.offer, call.muted
        if look != self.drawn:
            had = self.drawn is not None and look[0] == "an" == self.drawn[0]
            self.drawn = look
            self.draw_buttons(call)
            # A window that comes up by itself takes no key that was meant for another one: no button is chosen until Tab. (With nothing
            # chosen GTK takes the first button.)
            self.set_focus(self.mute if had else self.who)
        if call.phase == "spricht" and not self.timer:
            self.timer = GLib.timeout_add(1000, self.tick)
        elif call.phase != "spricht":
            self.stop_clock()

    def stop_clock(self):
        if self.timer:
            GLib.source_remove(self.timer)
            self.timer = 0

    def tick(self):
        self.state.set_label(says(self.call))
        self.main.phone_bar_says()
        return True

    def draw_buttons(self, call):
        while child := self.buttons.get_first_child():
            self.buttons.remove(child)
        phone = self.main.telefon

        def row(*parts):
            line = Gtk.Box(homogeneous=len(parts) > 1, halign=Gtk.Align.FILL if len(parts) > 1 else Gtk.Align.CENTER)
            for part in parts:
                line.append(part)
            self.buttons.append(line)
        if call.phase == "klingelt":
            write = Gtk.Button(label="Nachricht schicken", css_classes=["lichat-call-pill"], halign=Gtk.Align.CENTER)
            write.connect("clicked", lambda *_: self.main.phone_write(decline=True))
            self.buttons.append(write)
            row(Round("call-stop-symbolic", "Ablehnen", "red", phone.decline), Round("call-start-symbolic", "Annehmen", "green", self.main.phone_accept))
        elif call.phase == "vorbei":
            if call.offer:
                row(Round("audio-input-microphone-symbolic", "Sprachnachricht", "soft", self.main.phone_speak), Round("document-edit-symbolic", "Schreiben", "soft", self.main.phone_write))
            row(Round("window-close-symbolic", "Schließen", "soft", phone.away))
        else:
            self.mute = Round("microphone-disabled-symbolic", "Stumm", "on" if call.muted else "soft", lambda: phone.mute(not self.call.muted))
            self.mute.update_state([Gtk.AccessibleState.PRESSED], [Gtk.AccessibleTristate.TRUE if call.muted else Gtk.AccessibleTristate.FALSE])
            row(self.mute, Round("call-stop-symbolic", "Auflegen", "red", phone.hang_up))


class PhoneUI:
    """Part of the window."""

    telefon = phone_window = phone_bar = None
    phone_player = phone_again = phone_keeps = 0
    phone_button = None
    phone_ended = False

    def phone_receiver(self):
        self.phone_button = Gtk.Button(icon_name="call-start-symbolic", css_classes=["lichat-tool"], tooltip_text="Anrufen", visible=False)
        self.phone_button.update_property([Gtk.AccessibleProperty.LABEL], ["Anrufen"])
        self.phone_button.connect("clicked", lambda *_: self.phone_start(self.current))
        return self.phone_button

    def phone_over(self, below):
        """The window with the bar above it: back to the call."""
        self.phone_bar = Gtk.Button(css_classes=["lichat-call-bar"], visible=False)
        self.phone_bar.connect("clicked", lambda *_: self.phone_window and self.phone_window.present())
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        box.append(self.phone_bar)
        below.set_vexpand(True)
        box.append(below)
        return box

    def phone_ready(self):
        if self.telefon is None and not self.phone_ended:
            from .telefon import Telefon
            self.telefon = Telefon(self.phone_show, self.phone_missed)
        return self.telefon is not None

    def phone_visible(self):
        """The receiver: only where somebody can be called."""
        self.phone_button.set_visible(self.current is not None and not self.composing and bool(self.phone_account.phone_partner(self.current)))

    @property
    def phone_account(self):
        """The LiChat account – beside one at Mastodon as well (konten.py)."""
        return getattr(self.account, "lichat", self.account)

    @property
    def phone_busy(self):
        return self.telefon is not None and self.telefon.busy

    def phone_holds_mic(self):
        """Before anything opens the microphone: → True, said why, and it stays shut."""
        call = self.telefon.now if self.phone_busy else None
        if call is None or call.phase == "klingelt":
            return False
        self.show_notice(NOT_NOW)
        return True

    # ------------------------------------------------------------------------------------------ calling and answering

    def phone_start(self, cid):
        if cid is None or not self.phone_account.phone_partner(cid):
            return
        if self.phone_busy:
            self.phone_window.present()
            return
        if self.recorder_running() or getattr(self, "recorded", None):
            self.show_notice("Sende oder verwirf erst deine Aufnahme, dann kannst du anrufen.")
            return
        if self.phone_lacks():
            return
        self.phone_hush()
        self.phone_ready()
        self.telefon.call(self.phone_account, cid)

    def phone_accept(self):
        if self.phone_lacks():
            return
        if self.recorder_running():
            self.recording_pressed()               # it ends and waits here to be heard and sent
        self.phone_hush()
        self.telefon.accept()

    def phone_hush(self):
        """Nothing else speaks or listens during a call."""
        self.pause_voice()
        self.leave_sound()
        for maker in (self.round_maker, self.photo_maker):
            if maker is not None:
                maker.dialog.force_close()

    def phone_lacks(self):
        """Ubuntu does not bring everything for it: said once it is needed, with the command to copy."""
        from . import leitung
        why = leitung.possible()
        if why:
            from gi.repository import Gst
            Gst.update_registry()              # put in meanwhile?
            why = leitung.possible()
        if not why:
            return False
        lacks = re.search(r"Paket (\S+?)\.?$", why)
        ask = self.phone_dialog = Adw.AlertDialog(heading="Zum Telefonieren fehlt noch etwas",
                                                  body="Kopiere diesen Befehl, füge ihn im Programm „Terminal“ ein und drücke die Eingabetaste. Danach kannst du telefonieren.")
        ask.set_extra_child(Command("sudo apt install " + " ".join(dict.fromkeys([*([lacks[1]] if lacks else []), *NEEDED.split()]))))
        ask.add_response("zu", "Schließen")
        self.present()
        ask.present(self)
        return True

    def phone_write(self, decline=False):
        call = self.telefon.now
        if call is None:
            return
        self.telefon.decline() if decline else self.telefon.away()
        self.answer_from_note(call.chat)
        self.present()

    def phone_speak(self):
        call = self.telefon.now
        if call is None:
            return
        self.telefon.away()
        self.open_chat(call.chat)
        self.present()
        if self.current == call.chat:
            self.record()

    # ------------------------------------------------------------------------------------------ what the call does

    def phone_news(self, news):
        for item in news:
            if item.get("phone") == "verpasst":
                if item.get("melden"):
                    self.phone_missed(item["chat"], self.account.display(self.phone_account.phone_partner(item["chat"]) or ""))
            elif item.get("phone") and self.phone_ready():
                self.telefon.heard(self.phone_account, item)

    def phone_show(self, call):
        """With every change, in the main loop."""
        if self.telefon is None:                       # LiChat is ending
            return
        before = self.phone_window.call if self.phone_window is not None else None
        app = self.get_application()
        if self.phone_window is None:
            if call is None:
                return
            self.phone_window = CallWindow(self)
        rings, rang = call is not None and call.phase == "klingelt", before is not None and before.phase == "klingelt"
        self.phone_window.show_call(call)
        if call is not None and (before is None or before.phase == "vorbei" and call.phase != "vorbei") and not (rings and quiet_wanted()):
            self.phone_window.present()
        if rings and not rang:
            self.phone_ring(call)
        elif rang and not rings:
            self.phone_quiet()
        on = call is not None and call.phase not in ("klingelt", "vorbei")
        if on and not self.phone_keeps:
            self.phone_keeps = app.inhibit(self.phone_window, Gtk.ApplicationInhibitFlags.SUSPEND, "Sprachanruf")
        elif not on and self.phone_keeps:
            app.uninhibit(self.phone_keeps)
            self.phone_keeps = 0
        self.phone_bar_says()
        if (before and before.phase) != (call and call.phase):          # „Sprachanruf“ while it rings, then what became of it: here and in the list
            if self.current is not None and self.current in {c.chat for c in (before, call) if c is not None}:
                self.show_conversation()
            self.fill_list()

    def phone_bar_says(self):
        call = self.phone_window.call if self.phone_window is not None else None
        on = call is not None and call.phase not in ("klingelt", "vorbei")
        self.phone_bar.set_visible(on)
        if on:
            self.phone_bar.set_label("Verbindung unterbrochen" if call.phase == "weg" else f"Zurück zum Anruf · {says(call)}" if call.phase == "spricht" else "Zurück zum Anruf")

    def phone_ring(self, call):
        note = Gio.Notification.new("Sprachanruf")
        note.set_body(call.name if self.settings["vorschau"] else "Jemand ruft dich in LiChat an")
        note.set_priority(Gio.NotificationPriority.URGENT)           # stays until it is answered
        note.set_default_action("app.anruf-zeigen")
        note.add_button("Ablehnen", "app.anruf-ablehnen")
        note.add_button("Annehmen", "app.anruf-annehmen")
        self.last_notification = note
        self.get_application().send_notification(NOTE, note)
        if not quiet_wanted():
            from .ton import Player
            self.pause_voice()
            player = self.phone_player = Player()
            # made once and beside the window: it takes a tenth of a second
            threading.Thread(target=lambda: (ring_tone(), GLib.idle_add(lambda: self.phone_player is player and self.phone_sound())), daemon=True).start()

    def phone_sound(self):
        self.phone_again = GLib.timeout_add(int(RINGS_S * 1000), self.phone_sound)
        self.phone_player.play(ring_tone(), lambda _error: None)
        return False

    def phone_quiet(self):
        self.get_application().withdraw_notification(NOTE)
        if self.phone_again:
            GLib.source_remove(self.phone_again)
            self.phone_again = 0
        if self.phone_player:
            self.phone_player.stop()
            self.phone_player = None

    def phone_missed(self, cid, name):
        if self.is_active() and self.get_visible() and cid == self.current:
            return
        note = Gio.Notification.new("Verpasster Sprachanruf")
        note.set_body(name if self.settings["vorschau"] and name else "Jemand hat dich in LiChat angerufen")
        target = GLib.Variant.new_string(cid)
        note.set_default_action_and_target("app.oeffnen", target)
        self.last_notification = note
        self.get_application().send_notification(f"{NOTE}-{cid}", note)
        if self.notified is not None:
            self.notified.add(cid)                 # goes once the conversation is read

    def phone_from_note(self, what):
        """app.anruf-…, from the notification."""
        if self.telefon is None or self.telefon.now is None:
            return                                 # over meanwhile
        if what == "ablehnen":
            self.telefon.decline()
            return
        self.phone_window.present()
        if what == "annehmen":
            self.phone_accept()

    def phone_end(self):
        """LiChat ends: hung up, and the other side hears of it – without a network not for ever."""
        phone, self.telefon, self.phone_ended = self.telefon, None, True
        if phone is None:
            return
        if self.phone_window is not None:
            self.phone_quiet()
            self.phone_window.set_visible(False)
        if phone.busy:
            last = threading.Thread(target=phone.close, daemon=True)
            last.start()
            last.join(4)

    # ------------------------------------------------------------------------------------------ in the history

    def phone_rings(self, message):
        """The line says „Verpasst“ from the first moment, so that it is true whatever happens – but not while it still rings."""
        call = self.telefon.now if self.telefon is not None else None
        return call is not None and call.phase == "klingelt" and call.id == message["anruf"].get("id")

    def phone_line(self, cid, message, stamp):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        if stamp:
            box.append(Gtk.Label(label=stamp, css_classes=["lichat-stamp"]))
        rings = self.phone_rings(message)
        lost = not rings and missed(message, self.account.username)
        line = Gtk.Box(spacing=5, halign=Gtk.Align.CENTER, css_classes=["lichat-call-line"] + (["missed"] if lost else []))
        line.append(Gtk.Image(icon_name="call-start-symbolic", pixel_size=12))
        line.append(Gtk.Label(label="Sprachanruf" if rings else message["text"], wrap=True))
        if lost and message["anruf"].get("stand") != "fremd" and self.phone_account.phone_partner(cid):
            back = Gtk.Button(label="Zurückrufen", css_classes=["flat", "lichat-call-back"])
            back.connect("clicked", lambda *_: self.phone_start(cid))
            line.append(back)
        box.append(line)
        return box
