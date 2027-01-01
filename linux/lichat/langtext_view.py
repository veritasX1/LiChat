"""198a12be: a text too long for one message, and the page that shows a very long one whole."""

import os
from pathlib import Path

from gi.repository import Adw, Gdk, Gtk, Pango

from . import klartext, langtext
from .formatting import formatted
from .notizen import NOTES
from .photo_view import Staged


class LongTextUI:
    def too_long(self, text, special=None):
        """Said before anything happens: the text stays in the field. Where a file can go instead, it is offered – not for
        a [special] way (silent, later, with an effect): a file would go at once, and not silently."""
        if self.current == NOTES and not self.composing and not self.staged or langtext.fits(text):
            return False
        if self.composing or self.editing or special or self.current is None:
            self.show_notice("Der Text ist zu lang für eine Nachricht. Kürze ihn, bitte.")
            return True
        cid = self.current
        dialog = Adw.AlertDialog(heading="Der Text ist zu lang für eine Nachricht", body="Du kannst ihn als Textdatei senden.")
        dialog.add_response("abbrechen", "Abbrechen")
        dialog.add_response("datei", "Als Datei senden")
        dialog.set_response_appearance("datei", Adw.ResponseAppearance.SUGGESTED)
        dialog.set_default_response("datei")
        dialog.set_close_response("abbrechen")
        dialog.connect("response", lambda _d, answer: answer == "datei" and self.send_text_file(cid, text))
        dialog.present(self)
        return True

    def send_text_file(self, cid, text):
        if self.current != cid or self.composing:
            return
        data, path = text.encode("utf-8", "replace"), None
        try:
            held, path = klartext.file(".txt", len(data))
            with os.fdopen(held, "wb") as file:
                file.write(data)
        except (klartext.NoRoom, OSError):
            if path:
                Path(path).unlink(missing_ok=True)
            self.show_notice("Auf diesem Rechner ist dafür nicht genug Platz frei")
            return
        self.input.set_text("")
        self.set_staged(self.staged + [Staged(b"", "Text.txt", "text/plain", path=path, own=True)])
        self.send()

    def add_whole_text(self, box, message, mine):
        """Under a shortened bubble."""
        if not langtext.start(message.get("text") or ""):
            return
        button = Gtk.Button(label="Ganzen Text zeigen", css_classes=["flat", "lichat-whole-text"], halign=Gtk.Align.END if mine else Gtk.Align.START)
        button.connect("clicked", lambda *_: self.show_whole_text(message))
        box.append(button)

    def show_whole_text(self, message):
        from .app import SPOILER, bubble_markup
        text, whole = message["text"], message.get("effekt") == "tinte"
        dialog = Adw.Dialog(title="Ganzer Text", content_width=620, content_height=640)
        shown, model = [self.spoiler_shown(message)], Gtk.StringList()
        found = langtext.parts(text)

        def make(_f, item):
            label = Gtk.Label(wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR, xalign=0, selectable=True, margin_start=18, margin_end=18)
            label.connect("activate-link", clicked)
            item.set_child(label)

        def fill(_f, item):
            label = item.get_child()
            label.set_markup(bubble_markup(text, shown[0], whole, part=found[item.get_position()]))
            if not shown[0] and covered:
                label.update_property([Gtk.AccessibleProperty.LABEL], [f"Text mit verdeckter Stelle. {self.INK_WORDS}"])
            else:
                label.reset_property(Gtk.AccessibleProperty.LABEL)

        def clicked(label, uri):
            if not uri.startswith(SPOILER):
                return self.bubble_link(label, uri, message)
            shown[0] = True
            model.splice(0, model.get_n_items(), [str(k) for k in range(len(found))])
            return True
        covered = whole or any(span[2] == "spoiler" for span in formatted(text)[1])
        model.splice(0, 0, [str(k) for k in range(len(found))])
        factory = Gtk.SignalListItemFactory()
        factory.connect("setup", make)
        factory.connect("bind", fill)
        pieces = Gtk.ListView(model=Gtk.NoSelection(model=model), factory=factory, css_classes=["lichat-whole-page"])
        copy = Gtk.Button(icon_name="edit-copy-symbolic", tooltip_text="Ganzen Text kopieren")
        copy.update_property([Gtk.AccessibleProperty.LABEL], ["Ganzen Text kopieren"])

        def take(*_):
            Gdk.Display.get_default().get_clipboard().set(formatted(text)[0])
            copy.set_icon_name("object-select-symbolic")
        copy.connect("clicked", take)
        head = Adw.HeaderBar()
        head.pack_start(copy)
        view = Adw.ToolbarView(content=Gtk.ScrolledWindow(child=pieces, hscrollbar_policy=Gtk.PolicyType.NEVER, vexpand=True))
        view.add_top_bar(head)
        dialog.set_child(view)
        dialog.present(self)
