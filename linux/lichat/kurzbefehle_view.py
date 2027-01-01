"""What the keyboard does beyond opening and answering (9b3b15d0): the list of all shortcuts on Strg+?, LiChat's own text size, muting the open
conversation and Entf on a message."""
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, Gtk  # noqa: E402

SIZES = (80, 90, 100, 110, 125, 150, 175, 200)          # %, on top of „Großer Text“ of the system
NAMES = {"Ctrl": "Strg", "Shift": "Umschalt", "Delete": "Entf", "Löschen": "Entf", "Return": "Eingabe", "Menu": "Menü", "␣": "Leertaste"}      # libadwaita has no German for them
KEYS = (
    ("Gespräche", (("Neue Nachricht", "<Control>n"), ("Suchen", "<Control>f"), ("Angeheftete und oberste Gespräche", "<Control>1...9"),
                   ("Nächstes Gespräch", "<Control>Tab"), ("Voriges Gespräch", "<Control><Shift>Tab"),
                   ("Ungelesen oder gelesen", "<Control><Shift>u"), ("Hinweise ausblenden oder einblenden", "<Control><Alt>m"), ("Informationen", "<Control><Alt>i"), ("Zu Datum springen", "<Control>g"))),
    ("Nachrichten", (("Letzte eigene bearbeiten", "<Control>e"), ("Auf die letzte antworten", "<Control>r"), ("Auf die letzte reagieren", "<Control>t"), ("Reaktion im Menü", "1...6"),
                     ("Von Nachricht zu Nachricht", "Tab"), ("Menü der ausgewählten Nachricht", "Menu <Shift>F10"), ("Ausgewählte Nachricht löschen", "Delete"),
                     ("Ausgewähltes Foto ansehen und schließen", "space"))),
    ("Schreiben", (("Senden", "Return"), ("Neue Zeile", "<Shift>Return"), ("Fett", "<Control>b"), ("Kursiv", "<Control>i"), ("Unterstrichen", "<Control>u"),
                   ("Foto oder Datei einfügen", "<Control>v"))),
    ("Ansicht", (("Schrift größer", "<Control>plus"), ("Schrift kleiner", "<Control>minus"), ("Schrift wie im System", "<Control>0"), ("Menü", "F10"), ("Einstellungen", "<Control>comma"), ("Fenster schließen", "<Control>w"), ("Diese Übersicht", "<Control>question"))),
)


def name_keys(widget, inside=False, each=None):
    """The keys as they are printed on a German keyboard."""
    inside = inside or isinstance(widget, Adw.ShortcutLabel)
    if inside and isinstance(widget, Gtk.Label) and widget.get_label() in NAMES:
        widget.set_label(NAMES[widget.get_label()])
    if each and isinstance(widget, Gtk.SearchEntry):
        each(widget)
    child = widget.get_first_child()
    while child is not None:
        name_keys(child, inside, each)
        child = child.get_next_sibling()


def number_keys(popover, row):
    """1 … 6 in a menu: the reaction at that place, like Strg+T and a number on the Mac. The menu must not hold [row]:
    the emoji chooser in it holds the menu, and neither would ever go (16 MB each time, 1ad92bf0)."""
    there = row.weak_ref()

    def pressed(_controller, key, _code, state):
        number = next((n for n in range(6) if key in (Gdk.KEY_1 + n, Gdk.KEY_KP_1 + n)), None)
        if number is None or state & Gtk.accelerator_get_default_mod_mask():
            return False
        row = there()
        if row is None:
            return False
        button = row.get_first_child()
        for _ in range(number):
            button = button.get_next_sibling()
        button.emit("clicked")
        return True
    keys = Gtk.EventControllerKey()          # after the emoji chooser's own search, which hangs in here too
    keys.connect("key-pressed", pressed)
    popover.add_controller(keys)


class KeysUI:
    """Part of the window."""

    keys_dialog = text_system = None

    def show_shortcuts(self):
        if self.keys_dialog is not None:
            return
        dialog = self.keys_dialog = Adw.ShortcutsDialog(title="Tastaturkurzbefehle")
        for title, entries in KEYS:
            section = Adw.ShortcutsSection.new(title)
            for label, keys in entries:
                section.add(Adw.ShortcutsItem.new(label, keys))
            dialog.add(section)
        dialog.connect("closed", lambda *_: setattr(self, "keys_dialog", None))
        dialog.present(self)
        name_keys(dialog, each=lambda w: w.connect_after("search-changed", lambda *_: name_keys(dialog)))     # the found ones are new rows

    # ------------------------------------------------------------------------------------------ text size

    def text_setup(self):
        """At the start, and again whenever „Großer Text“ is changed in the system."""
        source = Gio.SettingsSchemaSource.get_default()
        if self.text_system is None and source and source.lookup("org.gnome.desktop.interface", True):
            self.text_system = Gio.Settings.new("org.gnome.desktop.interface")
            self.text_system.connect("changed::text-scaling-factor", lambda *_: self.text_apply())
        if self.settings["schrift"] != 100:
            self.text_apply()

    def text_apply(self):
        """All sizes are in pt, so the resolution of the text carries every one of them. 100: whatever the system says."""
        there, part = Gtk.Settings.get_default(), self.settings["schrift"]
        if part == 100:
            there.reset_property("gtk-xft-dpi")
        else:
            scale = self.text_system.get_double("text-scaling-factor") if self.text_system is not None else 1
            there.set_property("gtk-xft-dpi", int(96 * 1024 * scale * part / 100))

    def text_size(self, part):
        if part != self.settings["schrift"]:
            self.set_setting("schrift", part)
            self.text_apply()
        self.show_info(f"Schrift {part} %" if part != 100 else "Schrift wie im System")

    def open_menu_bar(self):
        self.menu_button.popup()

    def text_bigger(self):
        self.text_size(next((s for s in SIZES if s > self.settings["schrift"]), SIZES[-1]))

    def text_smaller(self):
        self.text_size(next((s for s in reversed(SIZES) if s < self.settings["schrift"]), SIZES[0]))

    def text_normal(self):
        self.text_size(100)

    # ------------------------------------------------------------------------------------------ the open conversation

    def mute_here(self):
        cid = self.current
        if cid is None or self.composing or not self.info.get_visible():
            return
        on = not self.account.chats[cid].get("stumm")
        self.account.mute(cid, on)
        self.fill_list()
        self.show_info("Hinweise ausgeblendet" if on else "Hinweise eingeblendet")

    def ask_delete_message(self, cid, message):
        ask = self.delete_dialog = Adw.AlertDialog(heading="Nachricht löschen?", body="Sie verschwindet nur bei dir, nicht bei den anderen. Unter „Zuletzt gelöscht“ holst du sie zurück.")
        ask.add_response("nein", "Abbrechen")
        ask.add_response("ja", "Löschen")
        ask.set_response_appearance("ja", Adw.ResponseAppearance.DESTRUCTIVE)
        ask.set_close_response("nein")
        ask.set_default_response("nein")
        ask.connect("response", lambda _d, answer: answer == "ja" and self.worker.do(lambda: self.account.delete_message(cid, message["mid"]),
                                                                                     lambda _r, error: (self.show_notice(error), self.fill_list(), self.show_conversation())))
        ask.present(self)
