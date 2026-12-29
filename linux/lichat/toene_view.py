"""The archive in the list, and the tones of notifications (c7726964). The tones are the files the phone has (shared/toene/raw); which one a
conversation has follows on all my devices, „Nachrichtenton“ and „Gruppenton“ are this computer's own."""
import json
import time
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gio, GLib, Gtk, Pango  # noqa: E402

from .konten import is_masto  # noqa: E402

HERE = Path(__file__).resolve().parent
NONE = "keiner"
APART_S = 2          # several messages at once: one tone


def folder():
    return next((p for p in (HERE / "toene", HERE.parents[1] / "shared" / "toene" / "raw") if (p / "toene.json").exists()), None)


def tones():
    """{id: entry}, in the order of the file."""
    if not hasattr(tones, "all"):
        place = folder()
        tones.all = {t["id"]: t for t in json.loads((place / "toene.json").read_text(encoding="utf-8"))["toene"]} if place else {}
    return tones.all


def known(tone):
    """None for what this computer does not have: a newer tone, or „android“, the phone's own."""
    return tone if tone == NONE or tone in tones() else None


def switched_off():
    """LiChat's own switches in the system settings › Benachrichtigungen: no notifications, no banners or no sounds."""
    source = Gio.SettingsSchemaSource.get_default()
    schema = source and source.lookup("org.gnome.desktop.notifications.application", True)
    if not schema:
        return False
    mine = Gio.Settings.new_full(schema, None, "/org/gnome/desktop/notifications/application/io-github-veritasx1-lichat/")
    return not all(mine.get_boolean(key) for key in ("enable", "show-banners", "enable-sound-alerts") if schema.has_key(key))


def name_of(tone):
    return "Keiner" if tone == NONE else tones()[tone]["name"] if tone in tones() else "Standard"


class Bell:
    """Plays one of them; nothing about sound is loaded before the first."""

    def __init__(self):
        self.pipeline = self.over = None

    def play(self, tone, over=None):
        """[over]: called once it is quiet again, whatever the reason."""
        self.stop()
        if tone not in tones():
            return
        from . import ton
        ton.Gst.init(None)
        try:
            pipeline = ton.Gst.parse_launch(f"filesrc name=datei ! decodebin ! audioconvert ! audioresample ! {ton.SINK}")
        except GLib.Error:
            return
        self.over = over
        pipeline.get_by_name("datei").set_property("location", str(folder() / (tones()[tone]["datei"] + ".ogg")))
        ton.named(pipeline)
        bus = pipeline.get_bus()
        bus.add_signal_watch()
        bus.connect("message", lambda _b, m: self.pipeline is pipeline and m.type in (ton.Gst.MessageType.EOS, ton.Gst.MessageType.ERROR) and self.stop())
        self.pipeline = pipeline
        pipeline.set_state(ton.Gst.State.PLAYING)

    def stop(self):
        pipeline, self.pipeline = self.pipeline, None
        if pipeline is not None:
            pipeline.get_bus().remove_signal_watch()
            from .ton import Gst
            pipeline.set_state(Gst.State.NULL)
        over, self.over = self.over, None
        if over is not None:
            over()


class TonesUI:
    """Part of the window."""

    bell = tones_dialog = None
    rang_at = 0

    # ------------------------------------------------------------------------------------------ archive

    def archive_row(self):
        self.archive_words = Gtk.Label(xalign=0, hexpand=True)
        self.archive_count = Gtk.Label(css_classes=["lichat-time"])
        box = Gtk.Box(spacing=6)
        box.append(self.archive_words)
        box.append(self.archive_count)
        self.archive_button = Gtk.Button(child=box, css_classes=["flat"], margin_start=8, margin_end=8, visible=False, hexpand=False)      # said, or the words in it widen the sidebar
        self.archive_button.connect("clicked", lambda *_: self.lookup_action("filter").change_state(
            GLib.Variant.new_string("alle" if self.filter == "archiviert" else "archiviert")))
        return self.archive_button

    def offer_archive(self):
        """The way in, and from there back; the number: in how many there is something new."""
        inside = self.filter == "archiviert"
        there = self.account.filtered("archiviert")
        new = 0 if inside else sum(1 for cid in there if self.account.unread(cid))
        self.archive_words.set_label("‹ Alle Gespräche" if inside else "Archiviert")
        self.archive_count.set_label(str(new) if new else "")
        self.archive_button.set_tooltip_text(f"{new} mit neuen Nachrichten" if new else None)
        self.archive_button.set_visible(inside or bool(there) and self.filter == "alle" and not self.search.get_text().strip())

    # ------------------------------------------------------------------------------------------ tones

    def many_in(self, cid):
        chat = self.account.chats[cid]
        if is_masto(cid):
            return len(chat["teilnehmer"]) > 1
        return len([u for u in chat["roster"] if u != self.account.username]) > 1 or bool(chat.get("title")) and not self.account.is_fedi(cid)

    def general_tone(self, group):
        return known(self.settings["gruppenton" if group else "nachrichtenton"]) or "zweiklang"

    def tone_for(self, cid):
        return known(self.account.tone(cid)) or self.general_tone(self.many_in(cid))

    def ring_for(self, item):
        """With a notification. Quiet: „Nicht stören“, sent „lautlos“, a call, a recording, a conversation by sound."""
        from .anruf_view import quiet_wanted
        now = time.monotonic()
        if (item.get("lautlos") and not item.get("mention") or self.phone_busy or self.recorder_running() or getattr(self, "sound_talk", None) is not None
                or now - self.rang_at < APART_S or quiet_wanted() or switched_off()):
            return
        self.rang_at = now
        self.try_tone(self.tone_for(item["chat"]))

    def try_tone(self, tone, over=None):
        if self.bell is None:
            self.bell = Bell()
        self.bell.play(tone, over)

    def listen_button(self, tone, name):
        """Only plays, so that a tone can be heard before it is chosen (985e58ed); once more: quiet."""
        button = Gtk.ToggleButton(icon_name="media-playback-start-symbolic", valign=Gtk.Align.CENTER, css_classes=["flat", "circular"])

        def look(plays):
            words = f"„{name}“ anhalten" if plays else f"„{name}“ anhören"
            button.set_icon_name("media-playback-stop-symbolic" if plays else "media-playback-start-symbolic")
            button.set_tooltip_text(words)
            button.update_property([Gtk.AccessibleProperty.LABEL], [words])

        def on(b):
            look(b.get_active())
            if b.get_active():
                self.try_tone(tone, lambda: b.set_active(False))
                if self.bell.over is None:              # it could not be played
                    b.set_active(False)
            elif self.bell.over is not None:
                self.bell.stop()
        look(False)
        button.connect("toggled", on)
        return button

    def show_general_tones(self):
        pages = Gtk.Stack(vhomogeneous=False)
        for key, label in (("nachrichtenton", "Nachrichten"), ("gruppenton", "Gruppen")):
            pages.add_titled(Adw.Bin(), key, label)

        def fill(*_):                           # each when it is looked at
            key, page = pages.get_visible_child_name(), pages.get_visible_child()
            if page.get_child() is None:
                page.set_child(self.tone_list(self.general_tone(key == "gruppenton"), None, lambda tone: self.set_setting(key, tone)))
        pages.connect("notify::visible-child", fill)
        fill()
        self.present_tones("Mitteilungstöne", pages, Gtk.StackSwitcher(stack=pages, halign=Gtk.Align.CENTER))

    def show_tones_of(self, cid):
        account = self.account
        self.present_tones("Mitteilungston", self.tone_list(known(account.tone(cid)), self.general_tone(self.many_in(cid)),
                                                            lambda tone: self.worker.do(lambda: account.set_tone(cid, tone), lambda _r, error: self.show_notice(error))))

    def present_tones(self, title, content, above=None):
        view = Adw.ToolbarView(content=Gtk.ScrolledWindow(child=content, hscrollbar_policy=Gtk.PolicyType.NEVER, propagate_natural_height=True))
        view.add_top_bar(Adw.HeaderBar())
        if above is not None:
            above.set_margin_bottom(8)
            view.add_top_bar(above)
        dialog = self.tones_dialog = Adw.Dialog(title=title, child=view, content_width=420, content_height=560)
        dialog.connect("closed", lambda *_: (self.bell and self.bell.stop(), setattr(self, "tones_dialog", None)))
        dialog.present(self)

    def tone_list(self, chosen, standard, choose):
        """A tap chooses one, the button beside it plays it. [standard]: for one conversation – what the general setting is, offered first (None)."""
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18, margin_start=16, margin_end=16, margin_top=8, margin_bottom=20)
        first = None

        def add(group, tone, name, about):
            nonlocal first
            check = Gtk.CheckButton(valign=Gtk.Align.CENTER, active=tone == chosen)
            if first is None:
                first = check
            else:
                check.set_group(first)

            def on(c):
                if c.get_active():
                    choose(tone)
            check.connect("toggled", on)
            row = Adw.ActionRow(title=name, subtitle=about, use_markup=False, activatable_widget=check)
            row.add_prefix(check)
            row.tone, row.listen = tone, None
            if (tone or standard) != NONE:
                row.listen = self.listen_button(tone or standard, name)
                row.add_suffix(row.listen)
            group.add(row)
        top = Adw.PreferencesGroup(description="Mit ▶ hörst du einen Ton an, ein Klick auf die Zeile wählt ihn aus. " + ("Er gilt für dieses Gespräch auf allen deinen Geräten." if standard else "Gilt nur auf diesem Rechner."))
        if standard:
            add(top, None, "Standard", f"Wie in den Einstellungen: {name_of(standard)}")
        add(top, NONE, "Keiner", "Nur die Mitteilung, ohne Ton")
        page.append(top)
        groups = {}
        for tone in tones().values():
            if tone["gruppe"] not in groups:
                groups[tone["gruppe"]] = Adw.PreferencesGroup(title=tone["gruppe"].split(" · ")[-1])       # „Synthetisch“ tells nobody anything (Michelle)
                page.append(groups[tone["gruppe"]])
            add(groups[tone["gruppe"]], tone["id"], tone["name"], tone["beschreibung"])
        return page

    def tone_choice(self, cid, popdown):
        tone = known(self.account.tone(cid))
        button = Gtk.Button(child=Gtk.Label(label=f"Mitteilungston: {name_of(tone) if tone else 'Standard'} …", xalign=0, ellipsize=Pango.EllipsizeMode.END),
                            css_classes=["flat"], halign=Gtk.Align.START)
        button.connect("clicked", lambda *_: (popdown(), self.show_tones_of(cid)))
        return button
