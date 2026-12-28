"""Who may invite on this server (3f187e40), in the window: a sentence instead of the button for whoever may not, and „Dein Server“ in the menu
for whoever runs it. The same words as ui/Einladen.kt. What the server said last counts until it answers again – nothing waits for it."""

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gio, Gtk  # noqa: E402

from .fedi_view import small  # noqa: E402


def who_invites(names):
    if not names:
        return "Einladen kann auf diesem Server nur der Betreiber."
    if len(names) == 1:
        return f"Einladen kann auf diesem Server nur der Betreiber: {names[0]}"
    return f"Einladen können auf diesem Server nur die Betreiber: {', '.join(names[:-1])} und {names[-1]}"


def still_open(count):
    return ("Eine Einladung, die jemand anderes verschickt hat, ist noch offen. Sie gilt danach nicht mehr." if count == 1
            else f"{count} Einladungen, die andere verschickt haben, sind noch offen. Sie gelten danach nicht mehr.")


class InviteUI:
    """Mixed into app.Window."""

    server_dialog = None

    def invite_setup(self):
        """From show_main."""
        action = Gio.SimpleAction.new("server", None)
        action.connect("activate", lambda *_: self.show_server())
        self.add_action(action)
        self.server_in_menu = False
        self.offer_server()
        self.menu_button.connect("notify::active", lambda button, _p: button.get_active() and self.ask_inviting(self.offer_server))

    def ask_inviting(self, then):
        """Beside the window and beside what is being sent; without a connection what it said last stays."""
        from .app import Worker
        account = self.account
        Worker.wait(account.ask_inviting, lambda _said, _error: account is self.account and then())

    def offer_server(self):
        mine = self.account.inviting()["ich"]
        if mine == self.server_in_menu:
            return
        found = [self.main_menu.get_item_attribute_value(i, "action", None) for i in range(self.main_menu.get_n_items())]
        actions = [a and a.get_string() for a in found]             # None: a section or a menu below
        if mine:
            self.main_menu.insert(actions.index("win.ueber"), "Dein Server …", "win.server")
        else:
            self.main_menu.remove(actions.index("win.server"))
        self.server_in_menu = mine

    def invite_entry(self, clicked):
        """„Jemanden einladen“, or who can."""
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        button = Gtk.Button(label="Jemanden einladen", css_classes=["flat"])
        button.connect("clicked", lambda *_: clicked())
        words = small("", max_width_chars=36, margin_start=10, margin_end=10, margin_top=4, margin_bottom=4, justify=Gtk.Justification.CENTER)
        words.set_xalign(0.5)
        box.append(button)
        box.append(words)

        def show():
            now = self.account.inviting()
            button.set_visible(now["darf"])
            words.set_visible(not now["darf"])
            words.set_label(who_invites([self.account.display(name) for name in now["betreiber"]]))
        show()
        self.ask_inviting(show)
        return box

    def show_server(self):
        from .app import UNREACHABLE
        account = self.account
        dialog = Adw.AlertDialog(heading="Dein Server")
        row = Adw.SwitchRow(title="Nur der Betreiber lädt ein")
        rows = Gtk.ListBox(css_classes=["boxed-list"], selection_mode=Gtk.SelectionMode.NONE)
        rows.append(row)
        foot, note = small(""), small("", "lichat-notice", visible=False)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        for child in (rows, foot, note):
            box.append(child)
        showing = [False]

        def show(error=None):
            only = account.inviting()["wer"] == "betreiber"
            showing[0] = True               # the switch follows, nobody moved it
            row.set_active(only)
            showing[0] = False
            row.set_sensitive(True)
            foot.set_label("Du betreibst diesen Server. " + ("Neue Leute kommen nur mit einer Einladung von dir dazu." if only
                                                              else "Zurzeit können alle, die ihn nutzen, weitere Leute einladen."))
            note.set_label("Keine Verbindung zum Server. Es bleibt, wie es war." if error in UNREACHABLE else error or "")
            note.set_visible(bool(error))
            self.offer_server()

        def work(job, done):
            from .app import Worker
            row.set_sensitive(False)
            Worker.wait(job, done)

        def store(only):
            work(lambda: account.set_inviting(only), lambda _now, error: show(error))

        def asked(now, error):
            if error or not now.get("offen"):
                show(error) if error else store(True)
                return
            ask = Adw.AlertDialog(heading="Nur noch selbst einladen?", body=f"{still_open(now['offen'])}\n\nWer schon dabei ist, bleibt dabei.")
            ask.add_response("nein", "Abbrechen")
            ask.add_response("ja", "Umstellen")
            ask.set_response_appearance("ja", Adw.ResponseAppearance.SUGGESTED)
            ask.set_close_response("nein")
            ask.connect("response", lambda _d, answer: store(True) if answer == "ja" else show())
            self.server_question = ask          # for the GUI test
            ask.present(self)

        def switched(*_):
            if showing[0]:
                return
            work(account.ask_inviting, asked) if row.get_active() else store(False)
        show()
        row.connect("notify::active", switched)
        self.ask_inviting(lambda: row.get_sensitive() and show())
        dialog.set_extra_child(box)
        dialog.add_response("fertig", "Fertig")
        dialog.server_row, dialog.server_foot, dialog.server_note = row, foot, note
        self.server_dialog = dialog
        dialog.present(self)
