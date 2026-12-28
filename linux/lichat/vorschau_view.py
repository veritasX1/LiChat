"""Previews of links in the window (569d76bb): the switch, off from the start; above the input what goes along, with a way to leave it out; and the
card under a message. Nothing is loaded for a card."""

import threading

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, GLib, Gtk, Pango  # noqa: E402

from . import vorschau  # noqa: E402
from .account import unb64  # noqa: E402

WIDTH, HEIGHT = 280, 170
PASTED = 5              # more signs than this at once were not typed


def texture(shown):
    try:
        return Gdk.Texture.new_from_bytes(GLib.Bytes.new(unb64(shown["bild"]))) if shown.get("bild") else None
    except GLib.Error:                # its head was in order, the rest is not
        return None


class PreviewUI:
    """Part of the window."""

    link_preview = None              # {"cid", "url", "made": None while it is being made}
    preview_before = ""
    preview_refused = frozenset()

    # ------------------------------------------------------------------------------------------ the switch

    def on_link_previews(self, action, value):
        if not value.get_boolean():
            action.set_state(value)
            self.set_setting("linkvorschau", False)
            self.drop_preview()
            return
        ask = self.link_preview_dialog = Adw.AlertDialog(
            heading="Vorschau für Links erstellen?",
            body="Schreibst du einen Link, ruft dein Rechner die Seite ab und schickt Titel und Bild verschlüsselt mit. Der Betreiber der Seite sieht dabei deine "
                 "Internetadresse, wie bei einem Besuch im Browser.\n\nWer deine Nachricht bekommt, ruft dafür nichts ab.")
        ask.add_response("nein", "Abbrechen")
        ask.add_response("ja", "Einschalten")
        ask.set_response_appearance("ja", Adw.ResponseAppearance.SUGGESTED)
        ask.set_close_response("nein")

        def answered(_dialog, response):
            if response == "ja":
                action.set_state(value)
                self.set_setting("linkvorschau", True)
        ask.connect("response", answered)
        ask.present(self)

    # ------------------------------------------------------------------------------------------ writing

    def preview_line(self):
        self.preview_row = Gtk.Box(spacing=10, margin_start=16, margin_end=16, margin_top=4, visible=False, css_classes=["lichat-replying"])
        self.preview_picture = Gtk.Picture(content_fit=Gtk.ContentFit.COVER, width_request=40, height_request=40, overflow=Gtk.Overflow.HIDDEN,
                                           css_classes=["lichat-link-small"], valign=Gtk.Align.CENTER)
        words = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True, valign=Gtk.Align.CENTER)
        self.preview_title = Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END, css_classes=["lichat-name"])
        self.preview_host = Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END, css_classes=["lichat-quote"])
        words.append(self.preview_title)
        words.append(self.preview_host)
        leave = Gtk.Button(icon_name="window-close-symbolic", css_classes=["flat", "circular"], tooltip_text="Vorschau weglassen", valign=Gtk.Align.CENTER)
        leave.connect("clicked", lambda *_: self.refuse_preview())
        self.preview_leave = leave
        for part in (self.preview_picture, words, leave):
            self.preview_row.append(part)
        return self.preview_row

    def drop_preview(self):
        self.link_preview = None
        self.preview_row.set_visible(False)

    def refuse_preview(self):
        if self.link_preview:
            self.preview_refused = self.preview_refused | {self.link_preview["url"]}
        self.drop_preview()
        self.input.grab_focus()

    def preview_typed(self, *_):
        """The page is asked only for an address that is finished: a space after it, or pasted as a whole. Half of one may be somebody else's."""
        text, before = self.input.get_text(), self.preview_before
        self.preview_before = text
        found = vorschau.links(text) if "||" not in text else []
        if self.link_preview and self.link_preview["url"] not in found:
            self.drop_preview()
        if not found:
            self.preview_refused = frozenset()
        if (not found or self.link_preview or not self.settings["linkvorschau"] or getattr(self, "_draft_loading", False) or self.composing or self.current is None
                or self.editing or getattr(self, "sound_bar", None) is not None or self.fedi_here()):
            return
        url = found[0]
        pasted = len(text) - len(before) > PASTED and url not in before
        if url in self.preview_refused or not (pasted or text[text.index(url) + len(url):][:1].isspace()):
            return
        if vorschau.leave_alone(url):
            return
        state = self.link_preview = {"cid": self.current, "url": url, "made": None}
        self.preview_title.set_label("Vorschau wird erstellt …")
        self.preview_host.set_label(vorschau.host(url))
        self.preview_picture.set_visible(False)
        self.preview_row.set_visible(True)

        def there(made):
            if self.link_preview is not state:          # sent, changed or left out meanwhile
                return False
            if made is None:
                self.preview_refused = self.preview_refused | {url}
                self.drop_preview()
                return False
            state["made"] = made
            picture = texture(made)
            self.preview_picture.set_paintable(picture)
            self.preview_picture.set_visible(picture is not None)
            self.preview_title.set_label(made["titel"])
            return False

        def make():
            try:
                made = vorschau.made(url)
            except Exception:                          # a page can say anything; the message goes without
                made = None
            GLib.idle_add(there, made)
        threading.Thread(target=make, daemon=True).start()

    def preview_elsewhere(self):
        """Another conversation is shown."""
        if self.link_preview and (self.composing or self.link_preview["cid"] != self.current):
            self.drop_preview()

    def take_preview(self):
        """What goes along with the message leaving now; one not ready is not waited for."""
        made = self.link_preview and self.link_preview["cid"] == self.current and self.link_preview["made"]
        self.drop_preview()
        self.preview_refused = frozenset()
        return made or None

    # ------------------------------------------------------------------------------------------ the card

    def preview_card(self, message, mine):
        """Which computer it is says the address, not the page; a click shows the whole address first."""
        shown = message["vorschau"]
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        picture = texture(shown)
        if picture is not None:
            height = min(HEIGHT, max(60, WIDTH * picture.get_height() // picture.get_width()))
            box.append(Gtk.Picture(paintable=picture, content_fit=Gtk.ContentFit.COVER, can_shrink=True, width_request=WIDTH, height_request=height))
        words = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, margin_start=12, margin_end=12, margin_top=8, margin_bottom=9)
        for text, lines, style in ((shown["titel"], 2, "lichat-link-title"), (shown.get("text"), 2, "lichat-link-words"), (vorschau.host(shown["url"]), 1, "lichat-link-host")):
            if text:
                words.append(Gtk.Label(label=text, xalign=0, wrap=lines > 1, wrap_mode=Pango.WrapMode.WORD_CHAR, lines=lines, width_chars=1, max_width_chars=1, hexpand=True,
                                       ellipsize=Pango.EllipsizeMode.END if lines > 1 else Pango.EllipsizeMode.START, css_classes=[style]))
        box.append(words)
        narrow = Adw.Clamp(child=box, maximum_size=WIDTH, tightening_threshold=WIDTH)          # a long description would widen it
        card = Gtk.Button(child=narrow, css_classes=["flat", "lichat-link-card"], overflow=Gtk.Overflow.HIDDEN, width_request=WIDTH, margin_top=2,
                          halign=Gtk.Align.END if mine else Gtk.Align.START)
        card.update_property([Gtk.AccessibleProperty.LABEL], [f"Link: {shown['titel']}, {vorschau.host(shown['url'])}"])
        card.connect("clicked", lambda *_: self.ask_open(shown["url"]))
        return card
