"""„Notiz an mich“ in the window (807d3617); a mixin of app.Window. What it is: notizen.py."""

from gi.repository import Gtk

from .eintrag_view import info_entry
from .notizen import NOTES, NOTES_TITLE

EMPTY = "Hier schreibst du dir selbst. Nur du siehst es, auf allen deinen Geräten."
ABOUT = ("Nur du siehst, was hier steht. Deine Notizen sind Ende-zu-Ende-verschlüsselt und erscheinen auf allen deinen Geräten. Löschst du eine, verschwindet sie überall.\n\n"
         "Hast du nur ein Gerät, liegen sie nur dort. Geht es verloren, hilft nur eine Sicherung.")


def notes_picture(size):
    """In place of initials."""
    frame = Gtk.Box(css_classes=["lichat-avatar"], valign=Gtk.Align.CENTER, halign=Gtk.Align.CENTER, hexpand=False, vexpand=False,
                    accessible_role=Gtk.AccessibleRole.PRESENTATION)          # both said: else it grows as the picture in it does
    frame.set_size_request(size, size)
    frame.append(Gtk.Image(icon_name="document-edit-symbolic", pixel_size=size // 2, hexpand=True, vexpand=True))
    return frame


class NotesUI:
    @property
    def in_notes(self):
        return self.current == NOTES and not self.composing

    def open_notes(self):
        account = self.account

        def done(cid, error):
            self.show_notice(error)
            if cid and self.account is account:
                self.open_chat(cid)
                self.input.grab_focus()
        self.worker.wait(account.notes_open, done)

    @staticmethod
    def notes_line():
        line = Gtk.Box(spacing=10)
        line.append(notes_picture(32))
        line.append(Gtk.Label(label=NOTES_TITLE, xalign=0, hexpand=True))
        return line

    def notes_entry(self, chosen, margin=0):
        """The row that leads there, above the people."""
        button = Gtk.Button(child=self.notes_line(), css_classes=["flat", "lichat-person"], margin_start=margin, margin_end=margin, margin_top=margin and 6, margin_bottom=margin and 6)
        button.update_property([Gtk.AccessibleProperty.LABEL], [NOTES_TITLE])
        button.connect("clicked", lambda *_: chosen())
        return button

    def notes_info(self, button):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, margin_start=14, margin_end=14, margin_top=12, margin_bottom=12)
        box.append(notes_picture(64))
        box.append(Gtk.Label(label=NOTES_TITLE, css_classes=["lichat-title"]))
        box.append(Gtk.Label(label=ABOUT, wrap=True, max_width_chars=36, xalign=0, margin_top=4, margin_bottom=4))
        box.append(info_entry("Fotos, Links und Dokumente …", lambda: (button.popdown(), self.show_media(NOTES))))
        box.append(self.date_button(button.popdown))
        button.set_popover(Gtk.Popover(child=box))
