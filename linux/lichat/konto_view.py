"""„Konto löschen …“ (0dfe02d9): what goes, what stays, and the own user name typed once more. A part of the window (app.Window). The words are
those of android/…/ui/KontoView.kt."""

import contextlib

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib, Gtk  # noqa: E402

from . import klartext, konto  # noqa: E402

ALL = "Du verlässt alle Gespräche. Der Server löscht deinen Account mit allem, was dazugehört, und LiChat löscht alles auf diesem Rechner. Das Programm bleibt installiert."
OTHERS = ("Bei anderen bleibt, was du ihnen geschickt hast. Auf deinen weiteren Geräten bleibt der Verlauf, bis du LiChat dort entfernst. "
          "Eine Sicherung bleibt in ihrem Ordner, deinen Account bringt sie nicht zurück.")
NAME = "Deinen Benutzernamen bekommt niemand mehr, auch du nicht."
MASTODON = "Dein Mastodon-Account wird hier abgemeldet. Bei deinem Anbieter bleibt er bestehen."
STILL_LISTED = ("Dein Mastodon-Account ist hier abgemeldet. Dein Anbieter war nicht erreichbar, dort bleibt LiChat eingetragen: "
                "Melde LiChat dort selbst ab, auf {} unter Einstellungen, Konto, Autorisierte Anwendungen.")
OPERATOR = "Du betreibst diesen Server. Ohne deinen Account verwaltet ihn in LiChat nur noch, wer sonst Betreiber ist."


class AccountEndUI:

    def ask_account_end(self):
        account = self.only_lichat()
        if account is None:
            return None
        lines = [ALL, OTHERS, NAME] + ([MASTODON] if self.masto else [])
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, margin_start=20, margin_end=20, margin_top=6, margin_bottom=10)
        for line in lines:
            box.append(Gtk.Label(label=line, wrap=True, xalign=0))
        operator = Gtk.Label(label=OPERATOR, wrap=True, xalign=0, visible=account.inviting()["ich"])
        box.append(operator)
        self.wait_beside(account.ask_inviting, lambda said, _error: said and operator.set_visible(said["ich"]))      # as the server says it now
        box.append(Gtk.Label(label=f"Gib zur Bestätigung deinen Benutzernamen ein: {account.username}", wrap=True, xalign=0, selectable=False, margin_top=10, css_classes=["heading"]))
        typed = Gtk.Entry(css_classes=["lichat-field"], input_hints=Gtk.InputHints.NO_SPELLCHECK | Gtk.InputHints.LOWERCASE)
        typed.update_property([Gtk.AccessibleProperty.LABEL], ["Benutzername zur Bestätigung"])
        box.append(typed)
        problem = Gtk.Label(wrap=True, xalign=0, css_classes=["error"], visible=False, accessible_role=Gtk.AccessibleRole.STATUS)
        box.append(problem)
        no, yes = Gtk.Button(label="Abbrechen"), Gtk.Button(label="Endgültig löschen", css_classes=["destructive-action"], sensitive=False)
        buttons = Gtk.Box(spacing=8, homogeneous=True, margin_start=20, margin_end=20, margin_top=10, margin_bottom=16)
        buttons.append(no)
        buttons.append(yes)
        rolls = Gtk.ScrolledWindow(child=box, hscrollbar_policy=Gtk.PolicyType.NEVER, propagate_natural_height=True)
        view = Adw.ToolbarView(content=rolls)
        view.add_top_bar(Adw.HeaderBar())
        view.add_bottom_bar(buttons)             # only these: in a very low window more would be cut off
        dialog = Adw.Dialog(title="Account endgültig löschen?", content_width=520, child=view)
        typed.connect("changed", lambda *_: yes.set_sensitive(typed.get_text().strip().lower() == account.username))
        no.connect("clicked", lambda *_: dialog.close())

        def busy(on):
            dialog.set_can_close(not on)
            typed.set_sensitive(not on)
            no.set_sensitive(not on)
            yes.set_sensitive(not on)
            yes.set_label("Wird gelöscht …" if on else "Endgültig löschen")

        def done(_r, error):
            if error:
                busy(False)
                problem.set_label(error)
                problem.set_visible(True)
                problem.announce(error, Gtk.AccessibleAnnouncementPriority.MEDIUM)
                return
            self.account_is_gone(dialog)

        def go(*_):
            if typed.get_text().strip().lower() != account.username:
                return
            problem.set_visible(False)
            busy(True)
            self.wait_beside(lambda: konto.delete_for_good(account), done)
        yes.connect("clicked", go)
        self.account_end_dialog = (dialog, typed, no, yes, problem)          # for the GUI test
        place, begun = rolls.get_vadjustment(), []

        def laid_out():
            if problem.get_visible():
                place.set_value(place.get_upper() - place.get_page_size())          # what went wrong stands at the end
            elif not begun and place.get_page_size() > 0:
                begun.append(True)
                if place.get_upper() <= place.get_page_size():
                    typed.grab_focus()               # else it would roll past what is lost
            return False
        place.connect("changed", lambda *_: GLib.idle_add(laid_out))
        dialog.present(self)
        no.grab_focus()
        return dialog

    @staticmethod
    def wait_beside(job, done):
        from .app import Worker
        Worker.wait(job, done)

    def account_is_gone(self, dialog):
        """The server knows it no more. Nothing here may write again while everything is deleted."""
        account, masto = self.only_lichat(), self.masto
        self.stop()
        if self.updates is not None:
            self.updates.end()

        def job():
            said = []
            if masto:
                try:
                    masto.leave()
                except Exception as error:
                    said.append(STILL_LISTED.format(masto.server) if getattr(error, "grund", None) == "nicht_erreichbar" else str(error))
                    with contextlib.suppress(Exception):       # its folder goes with the rest
                        masto.leave(only_here=True)
            with account.lock:
                account.save = lambda: None          # whatever still runs beside this writes nothing any more
                left = konto.wipe(self.folder, self.key_store, *self.what_else_is_ours())
            klartext.forget()
            return said + ([f"Auf diesem Rechner ließ sich nicht alles löschen: {', '.join(left)}"] if left else [])

        def done(said, error):
            dialog.set_can_close(True)
            if not said and not error:
                self.quit_all()
                return
            last = Adw.AlertDialog(heading="Dein Account ist gelöscht", body="\n\n".join(said or [error]))
            last.add_response("ende", "LiChat beenden")
            last.set_close_response("ende")
            last.connect("response", lambda *_: self.quit_all())
            self.account_end_dialog = (last,)
            last.present(self)
        dialog.set_can_close(False)
        self.wait_beside(job, done)

    def finish_account_end(self):
        """Before an account is opened (app.begin)."""
        if (self.folder / konto.BEGUN).exists():
            konto.finish(self.folder, self.key_store, *self.what_else_is_ours())

    def what_else_is_ours(self):
        """(is the folder LiChat's alone, what lies elsewhere). Beside another LiChat (LICHAT_ORDNER) neither: that is the other one's."""
        from . import update
        from .app import AUTOSTART, data_folder
        if self.separate or self.folder != data_folder():
            return False, ()
        return True, (AUTOSTART, (self.updates or update.Update()).cache.parent)
