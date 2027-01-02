"""The first start (3f187e40): how do you want to begin – an invitation, one's own Mastodon account, one's own server. One question per page,
nothing goes out before a click. The words are agreed with Michelle (28.12.2026)."""

import sys
import urllib.parse

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib, Gtk  # noqa: E402

from . import oeffnen  # noqa: E402
from .account import UNREACHABLE, Account, LiChatError, Server, complete_server, lay_aside  # noqa: E402
from .gruppenlink_view import AFTERWARDS, NEEDS_ACCOUNT, NO_INVITATION  # noqa: E402
from .masto import FOLDER, SAID, Masto  # noqa: E402

GUIDE = "https://lisoftware.de/lichat/server.html"
INVALID = "Einladung ungültig"                    # what the server says for: unknown, used, mistyped
WRONG = "Diese Einladung gilt nicht. Vielleicht ist sie abgelaufen, schon benutzt oder nicht ganz richtig abgetippt. Prüf den Code oder bitte um eine neue Einladung."
NO_SERVER = "Diesen Server erreicht LiChat gerade nicht. Prüf die Adresse und deine Internetverbindung und versuch es noch einmal."
RIGHTS = ("Bei Mastodon lässt sich der Zugriff nicht auf private Nachrichten beschränken. LiChat darf deshalb alle deine Beiträge und Mitteilungen lesen, in deinem Namen schreiben, "
          "Bilder hochladen und Accounts blockieren. Es nutzt das nur für private Nachrichten.")
BROWSER = "Gleich öffnet sich dein Browser. Dort meldest du dich wie gewohnt an und erlaubst LiChat den Zugriff. Dein Kennwort erfährt LiChat nicht."
NEXT, AGAIN = "Weiter", "Noch einmal versuchen"
PLAIN = Gtk.InputHints.NO_SPELLCHECK | Gtk.InputHints.LOWERCASE


def words(text="", *css, **how):
    return Gtk.Label(label=text, wrap=True, max_width_chars=54, justify=Gtk.Justification.CENTER, css_classes=list(css) or ["lichat-words"], **how)


def column(title, sub):
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER, width_request=500,
                  margin_start=20, margin_end=20, margin_bottom=20, css_classes=["lichat-setup", "lichat-start"])
    box.append(words(title, "lichat-big"))
    box.append(words(sub, margin_bottom=6))
    return box


def problem():
    return words("", "lichat-problem", visible=False, accessible_role=Gtk.AccessibleRole.STATUS)


def say(label, text):
    label.set_label(text or "")
    label.set_visible(bool(text))
    if text:
        label.announce(text, Gtk.AccessibleAnnouncementPriority.MEDIUM)


def link(text, clicked):
    button = Gtk.Button(label=text, css_classes=["flat", "lichat-link"], halign=Gtk.Align.CENTER)
    button.connect("clicked", lambda *_: clicked())
    return button


def main_button(text, clicked):
    button = Gtk.Button(label=text, css_classes=["pill", "suggested-action"], halign=Gtk.Align.CENTER, margin_top=6)
    button.connect("clicked", lambda *_: clicked())
    return button


def way(icon, title, text):
    row = Gtk.Box(spacing=14, margin_start=6, margin_end=6, margin_top=8, margin_bottom=8)
    row.append(Gtk.Image(icon_name=icon, pixel_size=26, css_classes=["accent"]))
    middle = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True)
    middle.append(Gtk.Label(label=title, xalign=0, css_classes=["heading"]))
    middle.append(Gtk.Label(label=text, xalign=0, wrap=True, max_width_chars=48, css_classes=["lichat-words"]))
    row.append(middle)
    row.append(Gtk.Image(icon_name="go-next-symbolic"))
    return row


class MastoSignIn(Gtk.Box):
    """The page „Dein Mastodon-Account“: at the first start, and in a dialog later on. [done](masto) once it counts. [close]() ends what runs."""

    def __init__(self, folder, keys, done, typed=""):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        self.folder, self.keys, self.done, self.round, self.login, self.over = folder, keys, done, 0, None, False
        self.address = Gtk.Entry(placeholder_text="Zum Beispiel @erika@mastodon.example", css_classes=["lichat-field"], input_hints=PLAIN,
                                 text=typed or Masto.pending(folder) or "")
        self.address.update_property([Gtk.AccessibleProperty.LABEL], ["Deine Mastodon-Adresse"])
        self.address.connect("activate", lambda *_: self.begin())
        self.address.connect("changed", lambda *_: (self.suggest(), say(self.note, "")))
        self.append(self.address)
        self.servers = Gtk.Box(spacing=6, halign=Gtk.Align.CENTER, visible=False)
        self.append(self.servers)
        self.note = problem()
        self.append(self.note)
        both = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        both.append(words("Fediverse · unverschlüsselt", "lichat-fedi-open"))
        both.append(words("Dein Server und der andere Server können diese Nachrichten lesen."))
        self.append(both)
        self.append(words(RIGHTS))
        self.explained = words(BROWSER)
        self.append(self.explained)
        self.button = main_button("Im Browser anmelden", self.begin)
        self.append(self.button)

    def suggest(self):
        """Servers people know, from a list that came with LiChat – nothing is asked for it."""
        while (child := self.servers.get_first_child()) is not None:
            self.servers.remove(child)
        before, _, begun = self.address.get_text().strip().lower().rpartition("@")
        known = [] if len(begun) < 2 or before == "" and self.address.get_text().strip().startswith("@") else [s for s in Masto.servers() if s.startswith(begun) and s != begun][:3]
        for server in known:
            choice = Gtk.Button(label=server, css_classes=["pill", "lichat-suggestion"])
            choice.connect("clicked", lambda _b, s=server, b=before: (self.address.set_text(f"{b}@{s}" if b else s), self.address.grab_focus(), self.address.set_position(-1)))
            self.servers.append(choice)
        self.servers.set_visible(bool(known))

    def ready(self, text="", again=False):
        """The same page again: what was typed is still there."""
        self.login = None
        self.button.set_sensitive(True)
        self.button.set_label(AGAIN if again else "Im Browser anmelden")
        self.address.set_sensitive(True)
        self.explained.set_label(BROWSER)
        say(self.note, text)

    def begin(self):
        from .app import Worker
        if self.login:                         # waiting for the browser: its page once more
            self.open_browser()
            return
        typed = self.address.get_text().strip()
        try:
            Masto.parse(typed)
        except LiChatError as error:
            say(self.note, str(error))
            self.address.grab_focus()
            return
        self.round += 1
        mine = self.round
        self.button.set_sensitive(False)
        self.address.set_sensitive(False)
        say(self.note, "")
        gone = lambda: self.over or mine != self.round          # noqa: E731

        def begun(login, error):
            if gone():
                if login:
                    login.cancel()
                return
            if error:
                self.ready(error, again=error in UNREACHABLE)
                return
            self.login = login
            self.explained.set_label("Melde dich jetzt in deinem Browser an. LiChat macht danach von selbst weiter.")
            self.button.set_label("Browser noch einmal öffnen")
            self.button.set_sensitive(True)
            self.open_browser()
            Worker.wait(lambda: self.back(login, gone), came)

        def came(masto, error):
            if gone():
                return
            if error or masto is None:
                self.ready(error or SAID["nicht_fertig"], again=True)
            elif masto.asks:
                self.ask(masto)
            else:
                self.finished(masto)
        Worker.wait(lambda: Masto.begin(self.folder, typed, keys=self.keys), begun)

    def back(self, login, gone):
        address = login.wait(stop=gone)
        return Masto.finish(self.folder, address) if address else None

    def open_browser(self):
        oeffnen.link(self.login.url, self.get_root(), lambda words: say(self.note, words))

    def finished(self, masto):
        self.over = True
        self.done(masto)

    def ask(self, masto):
        """Somebody else than typed, or another account than the one here: nothing is kept before the answer."""
        from .app import Worker
        other = masto.asks == "anderes_konto"
        old = Masto.all(self.folder, self.keys) if other else []
        dialog = Adw.AlertDialog(heading=f"Als {masto.me} anmelden?", body=(
            f"Auf diesem Gerät ist {old[0].me} angemeldet. LiChat meldet diesen Account hier ab und entfernt seine Gespräche von diesem Gerät. Beim Anbieter bleiben sie bestehen."
            if old else f"Eingegeben hast du {masto.typed}. Im Browser angemeldet ist aber {masto.me}."))
        dialog.add_response("nein", "Abbrechen")
        dialog.add_response("ja", "Anmelden")
        dialog.set_response_appearance("ja", Adw.ResponseAppearance.DESTRUCTIVE if old else Adw.ResponseAppearance.SUGGESTED)
        dialog.set_close_response("nein")
        dialog.set_default_response("nein" if old else "ja")

        def answered(_dialog, answer):
            if answer == "ja":
                Worker.wait(masto.keep, lambda _r, error: self.ready(error) if error else self.finished(masto))
            else:
                Worker.wait(masto.refuse, lambda *_: None)
                self.ready("" if other else "Melde dich im Browser zuerst dort ab, dann kannst du den anderen Account wählen.")
        dialog.connect("response", answered)
        self.question = dialog                 # for the GUI test
        dialog.present(self)

    def close(self):
        self.over = True


class StartUI:
    """Mixed into app.Window."""

    masto_page = None

    def start_fields(self):
        """What is typed stays when one goes back and forth."""
        if getattr(self, "f_invite", None) is not None:
            return
        capitals = Gtk.InputHints.UPPERCASE_WORDS
        self.f_invite = Gtk.Entry(placeholder_text="Einladungs-Link oder Code", css_classes=["lichat-field"], input_hints=Gtk.InputHints.NO_SPELLCHECK)
        self.f_server = Gtk.Entry(placeholder_text="Zum Beispiel chat.example", css_classes=["lichat-field"], input_hints=PLAIN, input_purpose=Gtk.InputPurpose.URL)
        self.f_first = Gtk.Entry(placeholder_text="Vorname", css_classes=["lichat-field"], input_hints=capitals, input_purpose=Gtk.InputPurpose.NAME)
        self.f_last = Gtk.Entry(placeholder_text="Nachname (freiwillig)", css_classes=["lichat-field"], input_hints=capitals, input_purpose=Gtk.InputPurpose.NAME)
        self.f_name = Gtk.Entry(placeholder_text="Benutzername", css_classes=["lichat-field"], input_hints=PLAIN)
        for entry in (self.f_invite, self.f_server, self.f_first, self.f_last, self.f_name):
            entry.update_property([Gtk.AccessibleProperty.LABEL], [entry.get_placeholder_text().removeprefix("Zum Beispiel ")])
        self.f_server.update_property([Gtk.AccessibleProperty.LABEL], ["Adresse des Servers"])
        self.name_touched = False

        def pasted(*_):
            # Olaf 10.10.: a pasted invitation link brings the server along – only the name is left to type
            given = Account.parse_link(self.f_invite.get_text())
            if kind := self.link_named(self.f_invite.get_text()):                 # 3f42b407: looks like an invitation, but is none
                self.keep_link(self.f_invite.get_text())
                self.f_invite.set_text("")
                if getattr(self, "invite_note", None) is not None:
                    say(self.invite_note, NO_INVITATION[kind[0]] + NEEDS_ACCOUNT + AFTERWARDS[kind[0]])
                return
            if given and given["art"] == "einladung":
                if given["server"]:
                    self.f_server.set_text(urllib.parse.unquote(given["server"]))
                self.f_invite.set_text(given["code"])
        self.f_invite.connect("changed", pasted)
        self.f_invite.connect("activate", lambda *_: self.check_invitation())
        self.f_server.connect("activate", lambda *_: self.check_invitation())

        def suggest(*_):
            if not self.name_touched:
                self.f_name.set_text(Account.suggest_username(self.f_first.get_text(), self.f_last.get_text()))
        self.f_first.connect("changed", suggest)
        self.f_last.connect("changed", suggest)
        self.f_name.connect("changed", lambda e: setattr(self, "name_touched", self.name_touched or (
            e.has_focus() and e.get_text() != Account.suggest_username(self.f_first.get_text(), self.f_last.get_text()))))
        for entry in (self.f_first, self.f_last, self.f_name):
            entry.connect("activate", lambda *_: self.sign_in())
        self.setup_note, self.setup_button = problem(), main_button("Account erstellen", self.sign_in)
        self.setup_missing, self.signing_in = words(), False
        for entry in (self.f_server, self.f_invite, self.f_name):
            entry.connect("changed", lambda *_: self.show_missing())
        # A taken user name: free ones to click (ebc3d629)
        self.setup_suggestions = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, halign=Gtk.Align.CENTER, max_children_per_line=3, column_spacing=6, visible=False)

    def show_missing(self):
        """Why „Account erstellen“ is grey (86741e56)."""
        missing = [name for name, there in (("Server", complete_server(self.f_server.get_text())), ("Einladung", self.f_invite.get_text().strip()),
                                            ("Benutzername", Account.suggest_username(self.f_name.get_text()))) if not there]
        self.setup_button.set_sensitive(not missing and not self.signing_in)
        self.setup_missing.set_label("Es fehlt noch: " + " und ".join(filter(None, (", ".join(missing[:-1]), missing[-1]))) if missing else "")
        self.setup_missing.set_visible(bool(missing) and not self.signing_in)

    def show_page(self, box, back=None, focus=None):
        """[back]: where the arrow leads; none on the first page. Small windows scroll."""
        self.close_settings()
        if self.masto_page:
            self.masto_page.close()
            self.masto_page = None
        bar = Adw.HeaderBar(show_title=False, css_classes=["lichat-bar"])
        if back:
            arrow = Gtk.Button(icon_name="go-previous-symbolic", tooltip_text="Zurück")
            arrow.update_property([Gtk.AccessibleProperty.LABEL], ["Zurück"])
            arrow.connect("clicked", lambda *_: back())
            bar.pack_start(arrow)
        view = Adw.ToolbarView(content=Gtk.ScrolledWindow(child=box, hscrollbar_policy=Gtk.PolicyType.NEVER, propagate_natural_height=True), top_bar_style=Adw.ToolbarStyle.FLAT)
        view.add_top_bar(bar)
        view.add_css_class("lichat-setup")
        self.set_content(view)
        if focus:
            focus.grab_focus()

    def take(self, entry):
        """The entry out of the page it was on."""
        if entry.get_parent() is not None:
            entry.get_parent().remove(entry)
        return entry

    def show_unopened(self):
        """There is an account, it only does not open right now (the keyring is locked, a file cannot be read): why, and what helps."""
        box = column("LiChat kann deinen Account gerade nicht öffnen", "Er ist noch da.")
        self.open_why = problem()
        box.append(self.open_why)
        again = Gtk.Button(label="Noch einmal versuchen", css_classes=["lichat-blue"], halign=Gtk.Align.CENTER)
        again.connect("clicked", lambda *_: self.begin())
        box.append(again)
        self.open_again = again
        if self.with_masto(None) is not None:            # that one is not concerned
            box.append(link("Nur Mastodon öffnen", lambda: self.again_main(None)))
        box.append(link("Neu einrichten …", self.ask_new_setup))
        self.show_page(box, focus=again)
        say(self.open_why, self.unopened)

    def ask_new_setup(self):
        ask = self.new_setup_dialog = Adw.AlertDialog(heading="LiChat neu einrichten?", body=(
            "Mit deiner Sicherung bekommst du deinen Account zurück. Ohne sie brauchst du eine neue Einladung und kommst an deinen bisherigen Account nicht mehr heran. "
            "Seine Dateien werden nicht gelöscht, nur beiseitegelegt."))
        ask.add_response("nein", "Abbrechen")
        ask.add_response("ja", "Neu einrichten")
        ask.set_response_appearance("ja", Adw.ResponseAppearance.DESTRUCTIVE)
        ask.set_close_response("nein")
        ask.set_default_response("nein")

        def answered(_d, answer):
            if answer != "ja":
                return
            try:
                lay_aside(self.folder, self.key_store, ("einstellungen.json", FOLDER, "wartender-link.txt"))
            except Exception as error:               # nothing is lost: account.json is still in its place
                print(f"Fehler: Beiseitelegen – {type(error).__name__}", file=sys.stderr, flush=True)
                failed = problem()
                say(failed, "Das ging gerade nicht. Dein Account ist noch da.")
                self.open_again.get_parent().append(failed)
                return
            self.begin()
        ask.connect("response", answered)
        ask.present(self)

    def show_setup(self, said_now=""):
        if self.unopened:
            self.show_unopened()
            return
        self.start_fields()
        box = column("Willkommen bei LiChat", "Wie möchtest du anfangen?")
        # 86741e56: the invitation is what nearly everybody has, it stands alone
        ways, others = (Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE, css_classes=["boxed-list"]) for _ in range(2))
        for there, icon, title, text in (
                (self.show_invitation, "mail-unread-symbolic", "Ich habe eine Einladung", "Du hast einen Link oder Code bekommen. Was ihr euch in LiChat schreibt, ist verschlüsselt: Nur ihr könnt es lesen."),
                (self.show_mastodon, "avatar-default-symbolic", "Ich habe einen Mastodon-Account", "Schreib privat mit Leuten auf Mastodon. Das ist unverschlüsselt: Die beteiligten Server können mitlesen."),
                (self.show_own_server, "network-server-symbolic", "Eigenen Server einrichten", "Für dich, deine Familie oder deinen Verein. Eine Anleitung führt dich Schritt für Schritt.")):
            row = Gtk.ListBoxRow(child=way(icon, title, text))
            row.update_property([Gtk.AccessibleProperty.LABEL], [title])
            row.there = there
            (others if ways.get_row_at_index(0) else ways).append(row)
        for one in (ways, others):
            one.connect("row-activated", lambda _l, row: row.there())
        self.start_ways, self.start_others = ways, others
        said = problem()
        say(said, said_now)
        box.append(said)
        if (waiting := self.link_waits()) is not None:
            box.append(waiting)
        box.append(ways)
        box.append(Gtk.Label(label="Andere Möglichkeiten", xalign=0, css_classes=["heading"], margin_top=6, accessible_role=Gtk.AccessibleRole.HEADING))
        box.append(others)
        box.append(link("Ich nutze LiChat schon auf einem anderen Gerät", self.show_link_setup))
        box.append(link("Aus einer Sicherung wiederherstellen", self.show_restore))
        box.append(words("Nichts davon? Frag jemanden mit einem LiChat-Server nach einer Einladung."))
        self.show_page(box, focus=ways.get_row_at_index(0))

    # ------------------------------------------------------------------------------------------ an invitation

    def again_accounts(self, lichat):
        """Signed in to LiChat, perhaps beside Mastodon."""
        self.stop()
        self.shown = self._draft_cid = None
        self.account = self.with_masto(lichat)

    def before_setup(self):
        """Where the arrow of a first page leads: to the start, or back into the window when there is an account already."""
        self.show_setup() if self.account is None else self.again_main(self.only_lichat())

    def open_guide(self):
        def failed(words):
            dialog = Adw.AlertDialog(heading="Anleitung", body=f"{words}\n\n{GUIDE}")
            dialog.add_response("ok", "Schließen")
            dialog.present(self)
        oeffnen.link(GUIDE, self, failed)

    def show_invitation(self, said="", ask=None):
        """The link or the code; for a code alone also the server. [ask]: show the server field."""
        if self.unopened:                      # a link from outside
            self.show_unopened()
            return
        self.start_fields()
        box = column("Deine Einladung", "Füge den Link oder Code ein, den du bekommen hast.")
        box.append(self.take(self.f_invite))
        self.paste_button = link("Link oder Code einfügen", self.paste_invitation)
        box.append(self.paste_button)
        self.invite_note = problem()
        if ask if ask is not None else bool(self.f_server.get_text()):
            box.append(words("Zu einem Code gehört die Adresse des Servers. Sie steht in deiner Einladung."))
            box.append(self.take(self.f_server))
        else:
            box.append(words("Hast du nur einen Code? Dann fragt LiChat gleich noch nach der Adresse des Servers."))
        box.append(self.invite_note)
        self.invite_button = main_button(AGAIN if said == NO_SERVER else NEXT, self.check_invitation)
        box.append(self.invite_button)
        box.append(link("Einladung per Ton empfangen", lambda: self.listen("einladung", self, self.heard_invitation)))
        box.append(words("Das andere Gerät spielt dafür ein paar Töne ab. Halte beide nah aneinander."))
        if self.account is not None:                       # Mastodon came first: the start page is not shown any more
            box.append(link("Aus einer Sicherung wiederherstellen", self.show_restore))
        self.show_page(box, self.before_setup, self.f_server if ask and not self.f_server.get_text() else self.f_invite)
        say(self.invite_note, said)

    def paste_invitation(self):
        """The clipboard is read only at the click (86741e56)."""
        def read(clipboard, result):
            try:
                copied = (clipboard.read_text_finish(result) or "").strip()
            except GLib.Error:                       # nothing in it, or a picture
                copied = ""
            say(self.invite_note, "" if copied else "In der Zwischenablage liegt kein Text.")
            if copied:
                self.f_invite.set_text(copied[:2000])
                self.f_invite.grab_focus()
                self.f_invite.set_position(-1)
        self.get_clipboard().read_text_async(None, read)

    def heard_invitation(self, given):
        self.f_invite.set_text(given)
        self.check_invitation()

    def check_invitation(self):
        """Is there a server at all? Whether the invitation counts it says only with the name."""
        from .app import Worker
        code, server = self.f_invite.get_text().strip(), complete_server(self.f_server.get_text())
        if not code:
            say(self.invite_note, "Bitte die Einladung eintragen.")
            self.f_invite.grab_focus()
            return
        if not server:
            self.show_invitation(ask=True)
            return
        self.f_server.set_text(server)
        try:
            place = Server(server)
        except LiChatError as error:
            self.show_invitation(str(error), ask=True)
            return
        button = self.invite_button
        button.set_sensitive(False)
        say(self.invite_note, "")

        def looked(_there, error):
            if button is not self.invite_button or button.get_root() is None:
                return                       # gone back meanwhile
            self.show_invitation(NO_SERVER, ask=True) if error else self.show_name()
        Worker.wait(lambda: place.call("GET", "/v1/health"), looked)

    def show_name(self):
        box = column("Wie heißt du?", "So sehen dich die anderen.")
        for child in (self.f_first, self.f_last, self.f_name):
            box.append(self.take(child))
        box.append(words("Den Benutzernamen sehen dein Server und alle, mit denen du schreibst. Du kannst ihn frei wählen: klein, ohne Leerzeichen. Er bleibt für immer. Ein Kennwort brauchst du nicht. "
                         "Vor- und Nachname gehen nur an deine Gesprächspartner und dürfen leer bleiben."))
        for child in (self.setup_note, self.setup_suggestions, self.setup_button, self.setup_missing):
            box.append(self.take(child))
        say(self.setup_note, "")
        self.show_missing()
        self.show_page(box, self.show_invitation, self.f_first)

    def sign_in(self):
        from .app import autostart
        server, invite = complete_server(self.f_server.get_text()), self.f_invite.get_text().strip()
        name = Account.suggest_username(self.f_name.get_text())
        first, last = self.f_first.get_text().strip(), self.f_last.get_text().strip()
        if not (server and invite):
            self.show_invitation(ask=bool(invite))
            return
        if not name:
            say(self.setup_note, "Bitte einen Benutzernamen eintragen.")
            self.f_name.grab_focus()
            return
        self.signing_in = True
        self.show_missing()
        say(self.setup_note, "")
        folder, store = self.folder, self.key_store

        def job():
            try:
                account = Account.register(folder, server, invite, name, (lambda: store.create(folder)) if store else None)
            except LiChatError as error:
                if error.suggestions:
                    return error.suggestions
                if INVALID in str(error):
                    raise LiChatError(WRONG) from None
                raise
            if first or last:
                account.set_name(first, last)
            if account.invited_by:
                # invited by someone: they are a contact at once and their conversation is open – „direkt loslegen“
                account.add_contact(account.invited_by)
                self.after_setup = account.chat_with(account.invited_by)
            return account

        def done(account, error):
            self.signing_in = False
            self.show_missing()
            self.setup_suggestions.remove_all()
            self.setup_suggestions.set_visible(isinstance(account, list))
            if isinstance(account, list):
                say(self.setup_note, f"„{name}“ ist schon vergeben. Frei wären:")
                for free in account:
                    choice = Gtk.Button(label=free, css_classes=["pill", "lichat-suggestion"])
                    choice.connect("clicked", lambda _b, n=free: (self.f_name.set_text(n), setattr(self, "name_touched", True),
                                                                  self.setup_suggestions.set_visible(False), say(self.setup_note, "")))
                    self.setup_suggestions.append(choice)
                return
            if error:
                if error == WRONG or "Einladung" in error:
                    self.show_invitation(error, ask=True)
                elif error in UNREACHABLE:
                    say(self.setup_note, NO_SERVER)
                else:
                    say(self.setup_note, error)
                return
            self.again_accounts(account)
            if self.settings["hintergrund"] and not self.separate:
                autostart(True)
            self.show_main()
            if getattr(self, "after_setup", None):
                self.current = self.after_setup
                self.fill_list()
                self.show_conversation()

        self.worker.do(job, done)

    # ------------------------------------------------------------------------------------------ Mastodon, and one's own server

    def show_mastodon(self):
        box = column("Dein Mastodon-Account", "Wie lautet deine Mastodon-Adresse?")
        page = MastoSignIn(self.folder, self.key_store, self.masto_signed_in)
        box.append(page)
        self.show_page(box, self.show_setup, page.address)
        self.masto_page = page

    def show_own_server(self):
        box = column("Dein eigener Server", "Der Server stellt eure LiChat-Nachrichten zu. Lesen kann er sie nicht.")
        needs = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE, css_classes=["boxed-list"])
        for title, text in (("Ein Rechner, der immer an ist", "Zum Beispiel ein kleiner Rechner zu Hause oder ein gemieteter Server"),
                            ("Eine Adresse im Internet", "Zum Beispiel chat.example. Die Anleitung zeigt, wie du eine bekommst")):
            needs.append(Adw.ActionRow(title=title, subtitle=text))
        box.append(needs)
        box.append(main_button("Anleitung im Browser öffnen", self.open_guide))
        box.append(link("Mein Server läuft schon", lambda: self.show_invitation()))
        self.show_page(box, self.show_setup)
