"""The encrypted backup in the window (sicherung.py, f164, docs/SICHERUNG.md): „Sicherung …“ in the menu, „Aus einer Sicherung“ at the very beginning,
a conversation that waits, and the question when another device came back. Beside it „Blockierte Personen“ (1f800b4f).
The words are those of Android (ui/SicherungView.kt)."""

import secrets
import time
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gio, GLib, Gtk, Pango  # noqa: E402

from .account import Account  # noqa: E402
from .geraeteliste import ASIDE_FULL, CAME_BACK, LOOK_FIRST, MINE, STOPPED  # noqa: E402
from .sicherung import ENDING, ListsDiffer, digits, shown_code  # noqa: E402
from .stuecke import size_text  # noqa: E402

ABOUT = ("Eine verschlüsselte Datei in einem Ordner deiner Wahl. Damit und mit einem Sicherungscode aus 30 Ziffern kommst du nach einem verlorenen Gerät wieder in deinen Account, "
         "mit Verlauf, Bildern und Dateien. Über den Server geht davon nichts.")
CODE = ("Das ist dein Sicherungscode. Schreib die 30 Ziffern auf Papier und bewahre sie nicht bei der Sicherung auf. LiChat zeigt sie nur jetzt. Ohne sie ist die Datei wertlos, niemand kann sie "
        "dir wiedergeben.")
BACK = ("Du bekommst deinen Account mit dem Verlauf zurück. Danach nehmen dich deine Gesprächspartner wieder auf, sobald sie online sind. Bis dahin kannst du alles lesen, "
        "aber noch nicht schreiben.")
WHICH = ("erste", "zweite", "dritte", "vierte", "fünfte")
ANEW = "Das hilft, wenn dort ebenfalls niemand mehr im Gespräch ist, zum Beispiel weil LiChat neu eingerichtet wurde. Der Verlauf zieht mit um."
LATE, OTHER, DEVICES = "lichat-sicherung", "lichat-wiederhergestellt", "lichat-geraete"


def day(at, now=None):
    """„heute, 14:03“, „gestern, 9:12“, „24.12., 20:15“."""
    at, today = time.localtime(at), time.localtime(now)
    before = time.localtime(time.mktime((*today[:2], today.tm_mday - 1, 12, 0, 0, 0, 0, -1)))
    name = ("heute" if at[:3] == today[:3] else "gestern" if at[:3] == before[:3]
            else f"{at.tm_mday}.{at.tm_mon}." + ("" if at.tm_year == today.tm_year else str(at.tm_year)))
    return f"{name}, {at.tm_hour}:{at.tm_min:02d}"


def place(folder):
    """The folder as people know it."""
    folder, home = Path(folder), Path.home()
    return f"~/{folder.relative_to(home)}" if folder.is_relative_to(home) and folder != home else str(folder)


def folder_name(folder):
    folder = Path(folder)
    return "Persönlicher Ordner" if folder == Path.home() else folder.name or str(folder)


def first_folder(there):
    """Where the choice begins: the folder there is, else „Dokumente“ – not the home folder, where one click would put the files (Michelle)."""
    for folder in ((there or {}).get("ordner"), GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_DOCUMENTS)):
        if folder and Path(folder).is_dir():
            return folder
    return None


def code_entry(label="Sicherungscode, 30 Ziffern", most=30, changed=None):
    """Digits, in groups of five as they are typed."""
    entry = Gtk.Entry(placeholder_text=label, css_classes=["lichat-field", "lichat-digits"], input_purpose=Gtk.InputPurpose.DIGITS, input_hints=Gtk.InputHints.NO_SPELLCHECK)
    entry.update_property([Gtk.AccessibleProperty.LABEL], [label])

    def put(text):
        if entry.get_text() != text:
            entry.set_text(text)
            entry.set_position(-1)
        return False

    def typed(*_):
        text = shown_code(digits(entry.get_text())[:most])
        if text != entry.get_text():
            GLib.idle_add(put, text)            # not inside the change itself: the cursor would stay behind
        if changed:
            changed()
    entry.connect("changed", typed)
    return entry


def words(text, *css, **how):
    return Gtk.Label(label=text, wrap=True, xalign=0, css_classes=list(css) or ["lichat-subtitle"], **how)


class BackupUI:
    """Part of the window."""

    backup_doing = None              # None, "sichert", "spielt ein", "stellt wieder her"
    backup_part = 0.0                # how much of it is done
    backup_said = ("", False)        # what is said on the page, and whether it went wrong
    backup_new = backup_file = None  # (code, key, salt) while it is shown – kept nowhere; the file chosen to be read
    backup_group_asked = 0           # which group is typed back beside the last one
    backup_typed = ""                # stays when the page is drawn anew, because the daily one has just ended
    backup_dialog = blocked_dialog = return_dialog = warning_dialog = mine_dialog = differ_dialog = mine_asked = None
    mine_asking = False              # the server is being asked which those are
    backup_bars = ()

    def backup_setup(self):
        """From show_main, when the menu stands."""
        for name, job in (("sicherung", self.show_backup), ("blockierte", self.show_blocked)):
            action = Gio.SimpleAction.new(name, None)
            action.connect("activate", lambda *_, j=job: j())
            self.add_action(action)
        self.blocked_in_menu = False
        self.show_blocked_item()
        GLib.idle_add(self.ask_mine)
        GLib.idle_add(self.ask_return)
        GLib.idle_add(self.ask_missing)
        GLib.idle_add(self.warn_of_devices)

    def backup_net(self):
        """Not where every byte is paid for: the folder may be one that goes on to somewhere else."""
        return not Gio.NetworkMonitor.get_default().get_network_metered()

    # ------------------------------------------------------------------------------------------ doing it

    def backup_run(self, what, job, done):
        """On a thread of its own, one at a time; never beside the texts."""
        if self.backup_doing:
            return False
        self.backup_doing, self.backup_part, self.backup_said = what, 0.0, ("", False)

        def ended(result, error):
            self.backup_doing = None
            self.backup_said = (error or done(result) or "", bool(error))
            self.draw_backup()
        self.worker.wait(job, ended)
        self.draw_backup()
        self.backup_tick()
        return True

    def backup_tick(self):
        """The bars, while something goes on."""
        def move():
            for bar in self.backup_bars:
                bar.set_fraction(max(0.03, self.backup_part))
            return self.backup_doing is not None
        GLib.timeout_add(120, move)

    def backup_step(self, part):
        """From the thread that does it."""
        self.backup_part = part

    def backup_now(self, moved=False):
        """[moved]: another folder or another code – what was made before stays where it is."""
        account = self.only_lichat()

        def job():
            account.back_up(self.backup_step)

        def done(_):
            if self.get_application():
                self.get_application().withdraw_notification(LATE)
            return "Die Sicherung ist fertig." + (" Deine früheren Sicherungen löscht LiChat nicht mehr. Sie bleiben im Ordner, bis du sie selbst löschst." if moved else "")
        self.backup_run("sichert", job, done)

    def backup_look(self):
        """Every 15 s: is one due? And once, when there has been none for three days."""
        account = self.only_lichat() if self.account is not None else None
        if account is None or not account.backup:
            return
        if account.backup_due() and self.backup_net():
            self.backup_now()
        late = account.backup_late()
        if late and not self.backup_doing and account.backup.get("gesagt") != late:
            with account.lock:
                account.backup["gesagt"] = late
                account.save()
            said, wrong = self.backup_said
            self.backup_tell(LATE, "Keine neue Sicherung", f"Seit {day(late)} ist keine gelungen. {said if wrong else 'LiChat sichert nur, solange es läuft, und nicht über mobile Daten.'}")

    def backup_tell(self, name, title, text):
        note = Gio.Notification.new(title)
        note.set_body(text)
        self.last_notification = note
        if self.get_application():
            self.get_application().send_notification(name, note)

    # ------------------------------------------------------------------------------------------ the page

    def show_backup(self):
        if self.only_lichat() is None:
            return
        if not self.backup_doing:
            self.backup_said = ("", False)
        self.backup_file, self.backup_new, self.backup_typed = None, None, ""
        dialog = self.backup_dialog = Adw.Dialog(title="Sicherung", content_width=520, content_height=640)

        def closed(*_):
            self.backup_dialog = self.backup_new = self.backup_file = None
            self.backup_typed = ""
            self.backup_bars = ()
        dialog.connect("closed", closed)
        self.draw_backup()
        dialog.present(self)

    def draw_backup(self):
        dialog, account = self.backup_dialog, self.only_lichat() if self.account is not None else None
        if dialog is None or account is None:
            return
        self.backup_bars, self.backup_ways = [], {}
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18, margin_start=20, margin_end=20, margin_top=12, margin_bottom=24)
        bar = Adw.HeaderBar()
        if self.backup_new:
            dialog.set_title("Sicherungscode")
            back = Gtk.Button(icon_name="go-previous-symbolic", tooltip_text="Zurück")
            back.update_property([Gtk.AccessibleProperty.LABEL], ["Zurück zu Sicherung"])
            back.connect("clicked", lambda *_: (setattr(self, "backup_new", None), setattr(self, "backup_typed", ""), self.draw_backup()))
            bar.pack_start(back)
            self.code_page(page)
        else:
            dialog.set_title("Sicherung")
            self.backup_page(page, account)
        view = Adw.ToolbarView(content=Gtk.ScrolledWindow(child=page, hscrollbar_policy=Gtk.PolicyType.NEVER))
        view.add_top_bar(bar)
        dialog.set_child(view)

    def backup_group(self, page, below, title=None):
        """A list with what there is to say about it underneath."""
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        if title:
            box.append(Gtk.Label(label=title, xalign=0, css_classes=["heading"]))
        rows = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE, css_classes=["boxed-list"])
        box.append(rows)
        box.append(words(below))
        page.append(box)
        return rows

    def backup_way(self, rows, label, job, css=None):
        row = Adw.ActionRow(title=GLib.markup_escape_text(label), sensitive=not self.backup_doing, activatable=True, css_classes=["lichat-way", *([css] if css else [])])
        row.connect("activated", lambda *_: job())
        rows.append(row)
        self.backup_ways[label] = row
        return row

    def backup_value(self, rows, label, value, wrong=False, whole=None):
        row = Adw.ActionRow(title=label)
        row.add_suffix(Gtk.Label(label=value, ellipsize=Pango.EllipsizeMode.MIDDLE, tooltip_text=whole or value, xalign=1, width_chars=min(len(value), 34), max_width_chars=34, css_classes=["lichat-problem" if wrong else "dim-label"]))
        rows.append(row)

    def backup_going(self, rows, label):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_start=12, margin_end=12, margin_top=12, margin_bottom=12)
        box.append(Gtk.Label(label=label, xalign=0))
        bar = Gtk.ProgressBar()
        bar.update_property([Gtk.AccessibleProperty.LABEL], [label])
        self.backup_bars = [*self.backup_bars, bar]
        box.append(bar)
        rows.append(Gtk.ListBoxRow(child=box, activatable=False))

    def backup_page(self, page, account):
        said, wrong = self.backup_said
        if said:
            page.append(words(said, "lichat-problem" if wrong else "heading", accessible_role=Gtk.AccessibleRole.STATUS))
        there = account.backup
        if not there:
            self.backup_way(self.backup_group(page, ABOUT), "Sicherung einrichten …", self.backup_begin)
        else:
            rows = self.backup_group(page, "Einmal am Tag, solange LiChat läuft, nicht über mobile Daten. Die letzten zwei Sicherungen bleiben, ältere löscht LiChat. "
                                           "Nach einem neuen Sicherungscode oder in einem anderen Ordner bleiben die früheren liegen. In einem Cloud-Ordner sieht der Anbieter Name, Größe und Uhrzeit der Datei.")
            self.backup_value(rows, "Letzte Sicherung", day(there["zuletzt"]) if there.get("zuletzt") else "Noch keine", bool(account.backup_late()))
            if there.get("groesse"):
                self.backup_value(rows, "Größe", size_text(there["groesse"]))
            folder = Path(there["ordner"])
            self.backup_value(rows, "Ordner", folder_name(folder) if folder.is_dir() else "Nicht erreichbar", not folder.is_dir(), place(folder))
            if self.backup_doing == "sichert":
                self.backup_going(rows, "Wird gesichert …")
            else:
                self.backup_way(rows, "Jetzt sichern", self.backup_now)
            if folder.is_dir() and folder.stat().st_dev == account.folder.stat().st_dev:
                page.append(words("Der Ordner liegt auf diesem Rechner. Geht der Rechner kaputt oder verloren, ist die Sicherung mit weg. Kopier sie ab und zu woandershin."))

            count = there.get("ohne") if there.get("anhaenge", True) else 0
            rows = self.backup_group(page, "Ohne Bilder und Dateien wird die Sicherung viel kleiner. Die kleinen Vorschaubilder sind immer dabei." + (
                "" if not count else "\n\nIn der letzten Sicherung fehlt ein Bild oder eine Datei, weil sie nicht auf diesem Computer liegt." if count == 1
                else f"\n\nIn der letzten Sicherung fehlen {count} Bilder oder Dateien, weil sie nicht auf diesem Computer liegen."))
            switch = self.backup_switch = Adw.SwitchRow(title="Bilder und Dateien mitsichern", active=there.get("anhaenge", True))
            switch.connect("notify::active", lambda s, _p: account.set_backup(there["ordner"], attachments=s.get_active()))
            rows.append(switch)

            rows = self.backup_group(page, "Frühere Sicherungen brauchen weiter den Sicherungscode, mit dem sie gemacht wurden.")
            self.backup_way(rows, "Anderen Ordner wählen …", self.choose_backup_folder)
            self.backup_way(rows, "Neuen Sicherungscode erzeugen …", self.backup_begin)
            self.backup_way(rows, "Ausschalten …", self.ask_backup_off, "lichat-way-red")
            page.append(words("Wer die Datei und den Sicherungscode hat, hat deinen Account. Bewahre beides getrennt auf."))

        rows = self.backup_group(page, "Holt die Nachrichten aus einer Sicherung dieses Accounts dazu. Was schon da ist, kommt nicht doppelt.", "Verlauf wiederherstellen")
        if self.backup_doing == "spielt ein":
            self.backup_going(rows, "Wird wiederhergestellt …")
            return
        self.backup_way(rows, Path(self.backup_file).name if self.backup_file else "Datei wählen …", self.choose_backup_file)
        if self.backup_file:
            def typed():
                self.backup_typed = entry.get_text()
                go.set_sensitive(not self.backup_doing and len(digits(self.backup_typed)) == 30)
            entry = self.backup_code = code_entry(changed=typed)
            rows.append(Gtk.ListBoxRow(child=entry, activatable=False))
            go = self.backup_way(rows, "Wiederherstellen", lambda: self.backup_add(entry.get_text()))
            go.set_sensitive(False)
            entry.set_text(self.backup_typed)

    def backup_begin(self):
        self.backup_new, self.backup_said, self.backup_typed = Account.new_backup_code(), ("", False), ""
        self.backup_group_asked = secrets.randbelow(5)
        self.draw_backup()

    def code_page(self, page):
        """The code, once. One group of it by chance and the last one are typed back before it goes on: then all of it stands somewhere (f7ee5e73)."""
        code = self.backup_new[0]
        page.append(words(CODE))
        grid = Gtk.Grid(halign=Gtk.Align.CENTER, column_spacing=32, row_spacing=8, margin_top=6, margin_bottom=6)
        groups = shown_code(code).split()
        for number, group in enumerate(groups):
            grid.attach(Gtk.Label(label=group, css_classes=["lichat-backup-code"]), number % 2, number // 2, 1, 1)
        grid.update_property([Gtk.AccessibleProperty.LABEL], ["Sicherungscode: " + ", ".join(" ".join(g) for g in groups)])
        page.append(grid)
        page.append(words(f"Zur Kontrolle: Tipp die {WHICH[self.backup_group_asked]} und die letzte Fünfergruppe von deinem Zettel ab."))
        wrong = words("Das stimmt nicht überein.", "lichat-problem", visible=False, accessible_role=Gtk.AccessibleRole.STATUS)
        go = self.backup_go = Gtk.Button(label="Ordner wählen", css_classes=["pill", "suggested-action"], halign=Gtk.Align.CENTER, sensitive=False)
        go.connect("clicked", lambda *_: self.choose_backup_folder())

        def typed():
            text = digits(check.get_text())
            self.backup_typed = check.get_text()
            go.set_sensitive(text == wanted)
            wrong.set_visible(len(text) == 10 and text != wanted)
        at = 5 * self.backup_group_asked
        wanted = code[at:at + 5] + code[-5:]
        check = self.backup_check = code_entry("Diese zehn Ziffern", 10, typed)
        for child in (check, wrong, go):
            page.append(child)
        check.set_text(self.backup_typed)

    def choose_backup_folder(self):
        def chosen(dialog, result):
            try:
                folder = dialog.select_folder_finish(result)
            except GLib.Error:
                return                       # cancelled
            if folder.get_path():
                self.backup_folder_chosen(folder.get_path())
        dialog = Gtk.FileDialog(title="Ordner für die Sicherung wählen")
        begin = first_folder(self.only_lichat().backup)
        if begin:
            dialog.set_initial_folder(Gio.File.new_for_path(begin))
        dialog.select_folder(self, None, chosen)

    def backup_folder_chosen(self, folder):
        """With the code on the screen the backup is set up, else only the place changes. A first one is made at once."""
        account, new = self.only_lichat(), self.backup_new
        if new is None and not account.backup:
            return
        before = account.backup
        account.set_backup(folder, *(new[1:] if new else ()), attachments=(account.backup or {}).get("anhaenge", True))
        self.backup_new, self.backup_typed = None, ""
        self.draw_backup()
        self.backup_now(moved=bool(before and before.get("zuletzt") and (new or str(folder) != before["ordner"])))

    def ask_backup_off(self):
        ask = self.backup_ask = Adw.AlertDialog(heading="Sicherung ausschalten?", body="LiChat legt dann keine neuen Dateien mehr an. Die vorhandenen bleiben im Ordner.")
        ask.add_response("nein", "Abbrechen")
        ask.add_response("ja", "Ausschalten")
        ask.set_response_appearance("ja", Adw.ResponseAppearance.DESTRUCTIVE)
        ask.set_close_response("nein")
        ask.set_default_response("nein")          # Enter never removes anything

        def answered(_d, answer):
            if answer == "ja":
                self.only_lichat().set_backup(None)
                if self.get_application():
                    self.get_application().withdraw_notification(LATE)
                self.draw_backup()
        ask.connect("response", answered)
        ask.present(self)

    def choose_backup_file(self, then=None):
        def chosen(dialog, result):
            try:
                file = dialog.open_finish(result)
            except GLib.Error:
                return
            if file.get_path():
                (then or self.backup_file_chosen)(file.get_path())
        kind = Gtk.FileFilter(name="Sicherungen von LiChat")
        kind.add_pattern(f"*{ENDING}")
        kinds = Gio.ListStore.new(Gtk.FileFilter)
        kinds.append(kind)
        dialog = Gtk.FileDialog(title="Sicherung wählen")
        dialog.set_filters(kinds)
        dialog.open(self, None, chosen)

    def backup_file_chosen(self, path):
        self.backup_file, self.backup_said, self.backup_typed = path, ("", False), ""
        self.draw_backup()

    def backup_add(self, typed):
        account, source = self.only_lichat(), self.backup_file

        def done(count):
            self.backup_file, self.backup_typed = None, ""
            self.fill_list()
            self.show_conversation()
            return "Es war schon alles da." if not count else "1 Nachricht ist dazugekommen." if count == 1 else f"{count} Nachrichten sind dazugekommen."
        self.backup_run("spielt ein", lambda: account.add_history(source, typed, self.backup_step), done)

    # ------------------------------------------------------------------------------------------ at the beginning

    def show_restore(self, source=None, said=""):
        from .start_view import column, main_button, problem, say
        from .start_view import words as centred
        box = column("Aus einer Sicherung", BACK)
        choose = Gtk.Button(label=Path(source).name if source else "Datei wählen …", css_classes=["pill"], halign=Gtk.Align.CENTER)
        choose.connect("clicked", lambda *_: self.choose_backup_file(self.show_restore))
        box.append(choose)
        note = self.restore_note = problem()
        going = Gtk.ProgressBar(visible=False)
        going.update_property([Gtk.AccessibleProperty.LABEL], ["Dein Account kommt zurück …"])
        button = self.restore_button = main_button("Wiederherstellen", lambda: go())
        button.set_sensitive(False)
        entry = self.restore_code = code_entry(changed=lambda: button.set_sensitive(self.backup_doing is None and len(digits(entry.get_text())) == 30))
        entry.set_visible(source is not None)
        entry.connect("activate", lambda *_: button.get_sensitive() and go())
        for child in (entry, note, going, button):
            box.append(child)
        box.append(centred("Hast du das alte Gerät noch? Auf ihm wird LiChat dabei abgemeldet."))
        say(note, said)
        self.show_page(box, lambda: None if self.backup_doing else self.before_setup(), entry if source else choose)

        def go(alone=False):
            folder, store, typed = self.folder, self.key_store, entry.get_text()
            for child in (choose, entry, button):
                child.set_sensitive(False)
            say(note, "")
            going.set_visible(True)
            self.backup_doing, self.backup_part, self.backup_bars = "stellt wieder her", 0.0, [going]
            self.backup_tick()

            def job():
                try:
                    return Account.come_back(folder, source, typed, (lambda: store.create(folder)) if store else None, self.backup_step, alone=alone)
                except ListsDiffer as differ:
                    return differ                  # not an error: the person chooses
            self.worker.wait(job, done)

        def done(account, error):
            from .app import autostart
            self.backup_doing, self.backup_bars = None, ()
            if error or isinstance(account, ListsDiffer):
                for child in (choose, entry, button):
                    child.set_sensitive(True)
                going.set_visible(False)
                say(note, error or "")
                if not error:
                    self.ask_lists(account, lambda: go(alone=True))
                return
            self.again_accounts(account)
            if self.settings["hintergrund"] and not self.separate:
                autostart(True)
            self.show_main()

    def ask_lists(self, differ, alone):
        """The server's list of my devices does not go with the backup: nothing has been changed yet."""
        body = str(differ)
        if differ.can_link:
            body += "\n\nHast du LiChat noch auf einem zweiten Gerät, verbinde dieses damit. Den Verlauf holst du danach aus der Sicherung."
        if differ.can_alone:
            body += "\n\nVerwendest du nur dieses Gerät, werden alle anderen abgemeldet. Du kannst sie später neu verbinden."
        else:
            body += "\n\nHast du kein anderes Gerät mehr, wende dich an den Betreiber eures Servers."
        ask = self.differ_dialog = Adw.AlertDialog(heading="Deine Sicherung und der Server passen nicht zusammen.", body=body)
        ask.add_response("nein", "Abbrechen")
        if differ.can_link:
            ask.add_response("verbinden", "Mit einem anderen Gerät verbinden")
        if differ.can_alone:
            ask.add_response("allein", "Nur dieses Gerät verwenden")
            ask.set_response_appearance("allein", Adw.ResponseAppearance.DESTRUCTIVE)
        ask.set_close_response("nein")
        ask.set_default_response("nein")

        def answered(_d, answer):
            if self.differ_dialog is not ask:
                return
            self.differ_dialog = None
            if answer == "verbinden":
                self.show_link_setup()
            elif answer == "allein":
                sure = self.differ_dialog = Adw.AlertDialog(heading="Alle anderen Geräte abmelden?", body="Deine Kontakte sehen, dass sich deine Geräte geändert haben.")
                sure.add_response("nein", "Abbrechen")
                sure.add_response("ja", "Abmelden")
                sure.set_response_appearance("ja", Adw.ResponseAppearance.DESTRUCTIVE)
                sure.set_close_response("nein")
                sure.set_default_response("nein")

                def certain(_s, said):
                    self.differ_dialog = None
                    if said == "ja":
                        alone()
                sure.connect("response", certain)
                sure.present(self)
        ask.connect("response", answered)
        ask.present(self)

    # ------------------------------------------------------------------------------------------ which of the other devices are mine

    def ask_mine(self):
        """Back out of a backup: nothing goes out before the person has looked at their other devices. „Später“ leaves it so, the conversations
        say why, and it is asked again at the next start. Devices have no names outside, so the day they were signed in stands for them."""
        account = self.only_lichat() if self.account is not None else None
        asked = account.returned() if account else None
        if not asked or self.mine_dialog is not None or self.mine_asking:
            return False
        self.mine_asking, self.mine_asked = True, asked["geraete"]

        def found(devices, error):
            self.mine_asking = False
            if error:
                self.show_notice(error)
            elif devices and self.mine_dialog is None and account is self.only_lichat():
                self.show_mine(account, asked["am"], devices)
        self.worker.wait(account.return_devices, found)
        return False

    def ask_mine_once(self):
        """After each fetch: the question may only come up then. „Später“ holds as long as it is about the same devices."""
        account = self.only_lichat() if self.account is not None else None
        asked = account.returned() if account else None
        if asked and asked["geraete"] != self.mine_asked:
            self.ask_mine()

    def show_mine(self, account, at, devices):
        off = {d["key"] for d in devices if not d["mine"]}          # asked once more: as it was said, and somebody new is not taken for mine
        dialog = self.mine_dialog = Adw.AlertDialog(heading="Sind das deine Geräte?", body=(
            "Inzwischen ist ein Gerät dazugekommen. Behalte es nur, wenn du es gerade selbst verbunden hast." if any(d["new"] for d in devices) else
            "Auf diesen Geräten erscheinen gleich auch deine neuen Nachrichten. Was du nicht mehr hast oder nicht kennst, meldest du ab. "
            "Im Zweifel abmelden. Du kannst das Gerät später wieder verbinden."))
        rows = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE, css_classes=["boxed-list"], width_request=380)
        self.mine_buttons = {}
        for one in devices:
            title = "Gerade dazugekommenes Gerät" if one["new"] else "Anderes Gerät" if not at else f"Gerät aus der Sicherung, {day(at)}" if one["saved"] else "Gerät, nach der Sicherung dazugekommen"
            since = f"Laut Server angemeldet seit {day(one['since'])}" if one["since"] else "Laut Server nicht mehr angemeldet"
            row = Adw.ActionRow(title=title, subtitle=since, title_lines=0, subtitle_lines=0)
            button = Gtk.Button(label="Abmelden", css_classes=["flat", "destructive-action"], valign=Gtk.Align.CENTER)

            def show(b=button, key=one["key"], row=row, since=since):
                out = key in off
                b.set_label("Behalten" if out else "Abmelden")
                (b.remove_css_class if out else b.add_css_class)("destructive-action")
                row.set_subtitle("Wird abgemeldet" if out else since)
                dialog.set_response_label("meine", "Weiter" if len(off) == len(devices) else "Das sind meine Geräte")
            show()
            button.connect("clicked", lambda _b, key=one["key"], show=show: (off.symmetric_difference_update({key}), show()))
            row.add_suffix(button)
            rows.append(row)
            self.mine_buttons[one["key"]] = button
        dialog.set_extra_child(rows)
        dialog.add_response("spaeter", "Später")
        dialog.add_response("meine", "Das sind meine Geräte")
        dialog.set_response_appearance("meine", Adw.ResponseAppearance.SUGGESTED)
        dialog.set_close_response("spaeter")
        dialog.set_default_response("spaeter")          # Enter confirms nothing

        def answered(_d, answer):
            self.mine_dialog = None
            if answer != "meine":
                return

            def done(_r, error):
                self.show_notice(error)
                self.fill_list()
                self.show_conversation()
                self.ask_mine_once()          # somebody came onto the list in the meantime
            self.worker.wait(lambda: account.confirm_devices([d["key"] for d in devices if d["key"] not in off]), done)
        dialog.connect("response", answered)
        dialog.present(self)

    # ------------------------------------------------------------------------------------------ a conversation that waits

    def waits_box(self):
        """In place of the input: nobody has taken me in here again yet."""
        self.waits_bar = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, margin_start=24, margin_end=24, margin_top=6, margin_bottom=14, visible=False)
        self.waits_text = Gtk.Label(wrap=True, justify=Gtk.Justification.CENTER, css_classes=["lichat-subtitle"], accessible_role=Gtk.AccessibleRole.STATUS)
        self.waits_anew = Gtk.Button(label="Neues Gespräch beginnen …", css_classes=["flat", "lichat-link"], halign=Gtk.Align.CENTER)
        self.waits_anew.connect("clicked", lambda *_: self.ask_anew())
        self.waits_mine = Gtk.Button(label="Geräte ansehen", css_classes=["flat", "lichat-link"], halign=Gtk.Align.CENTER)
        self.waits_mine.connect("clicked", lambda *_: self.ask_mine())
        self.waits_bar.append(self.waits_text)
        self.waits_bar.append(self.waits_mine)
        self.waits_bar.append(self.waits_anew)
        return self.waits_bar

    def show_waits(self):
        """→ whether this conversation waits; the input is not there then."""
        cid, account = self.current, self.only_lichat()
        here = account is not None and cid is not None and not self.composing and cid in account.chats
        text = account.waiting_text(cid) if here else None
        self.waits_bar.set_visible(bool(text))
        if text:
            self.waits_text.set_label(text)
            self.waits_mine.set_visible(account.returned() is not None)
            self.waits_anew.set_visible(bool(account.chats[cid].get("wartet")) and not account.profiles.get("rueckkehr_offen"))
            self.input_line.set_visible(False)
        return bool(text)

    def ask_anew(self):
        cid, account = self.current, self.only_lichat()
        ask = self.anew_dialog = Adw.AlertDialog(heading="Neues Gespräch beginnen?", body=ANEW)
        ask.add_response("nein", "Abbrechen")
        ask.add_response("ja", "Beginnen")
        ask.set_response_appearance("ja", Adw.ResponseAppearance.SUGGESTED)
        ask.set_close_response("nein")

        def begun(new, error):
            if error:
                self.show_notice(error)
            elif self.current in (cid, None):
                self.open_chat(new)
            else:
                self.fill_list()
        ask.connect("response", lambda _d, answer: answer == "ja" and self.worker.do(lambda: account.begin_anew(cid), begun))
        ask.present(self)

    def backup_news(self, news):
        """Before anything is drawn: a conversation that goes on in another one, and a device that came back."""
        for item in news:
            if item.get("ersetzt") and item["ersetzt"] == self.current:
                self.current = item["chat"]
        if any("wiederhergestellt" in item for item in news):
            self.backup_tell(OTHER, "Dein Account wurde wiederhergestellt", "Aus einer Sicherung, auf einem anderen Gerät. Öffne LiChat, falls du das nicht warst.")
            self.ask_return()
        if any("geraet_fehlt" in item for item in news):
            self.ask_missing()
        if any(item.get("geraete_hinweis") for item in news):
            self.backup_tell(DEVICES, "Hinweis zu deinen Geräten", "Öffne LiChat, um ihn zu lesen.")
            self.warn_of_devices()
        for item in news:
            if item.get("zeigen"):
                self.show_notice(item["problem"])

    # ------------------------------------------------------------------------------------------ a device nobody confirmed, a list not of my devices

    def warn_of_devices(self):
        """One after the other, and again at the next start, until it is closed or the reason is gone."""
        account = self.only_lichat() if self.account is not None else None
        texts = account.device_warnings() if account else []
        if not texts or self.warning_dialog is not None:
            return False
        text = texts[0]
        stopped = text in (ASIDE_FULL, LOOK_FIRST) or text.startswith(STOPPED)
        heading = "Keine neuen Nachrichten" if stopped else {MINE: "Fremde Geräteliste", CAME_BACK: "Abgemeldetes Gerät"}.get(text, "Nicht bestätigtes Gerät")
        dialog = self.warning_dialog = Adw.AlertDialog(heading=heading, body=text)
        dialog.add_response("zu", "Schließen")
        if text == LOOK_FIRST or not stopped and text not in (MINE, CAME_BACK):
            dialog.add_response("geraete", "Geräte anzeigen")
            dialog.set_default_response("geraete")
        dialog.set_close_response("zu")

        def answered(_d, answer):
            self.warning_dialog = None

            def done(_r, error):
                self.show_notice(error)
                if not error and not self.warn_of_devices() and not account.device_warnings() and self.get_application():
                    self.get_application().withdraw_notification(DEVICES)
            self.worker.do(lambda: account.device_warning_read(text), done)
            if answer == "geraete":
                self.ask_mine() if text == LOOK_FIRST else self.show_devices()
        dialog.connect("response", answered)
        dialog.present(self)
        return False

    # ------------------------------------------------------------------------------------------ the server does not name a device of mine any more

    def ask_missing(self):
        """Only one of my devices takes another out (715c1e55). Closing it means keeping it; asked once."""
        account = self.only_lichat() if self.account is not None else None
        keys = account.missing_devices() if account else []
        if not keys or getattr(self, "missing_dialog", None) is not None:
            return False
        # the names of my devices stay on each of them, so none is said
        heading, body = ("Hast du eines deiner Geräte abgemeldet?", "Dein Server führt es nicht mehr auf.") if len(keys) == 1 else (
            "Hast du mehrere deiner Geräte abgemeldet?", "Dein Server führt sie nicht mehr auf.")
        ask = self.missing_dialog = Adw.AlertDialog(heading=heading, body=body)
        ask.add_response("behalten", "Behalten")
        ask.add_response("entfernen", "Entfernen")
        ask.set_response_appearance("entfernen", Adw.ResponseAppearance.DESTRUCTIVE)
        ask.set_close_response("behalten")
        ask.set_default_response("behalten")

        def answered(_d, answer):
            self.missing_dialog = None

            def done(_r, error):
                self.show_notice(error)
                if not error:
                    self.ask_missing()             # another one since
            self.worker.do(lambda: (account.remove_missing if answer == "entfernen" else account.keep_missing)(keys), done)
        ask.connect("response", answered)
        ask.present(self)
        return False

    # ------------------------------------------------------------------------------------------ another device of mine came back

    def ask_return(self):
        """Whoever has the file and the code could have done that. Unanswered it is asked again at the next start."""
        account = self.only_lichat() if self.account is not None else None
        there = account.profiles.get("wiederhergestellt") if account else None
        if not there or self.return_dialog is not None:
            return False
        ask = self.return_dialog = Adw.AlertDialog(heading="Dein Account wurde aus einer Sicherung wiederhergestellt", body=(
            f"Das war {day(there['at'])} auf einem anderen Gerät. Warst du es nicht, hat jemand deine Sicherung und den Sicherungscode. "
            "Entferne das Gerät dann und erzeuge einen neuen Sicherungscode."))
        ask.add_response("spaeter", "Später")
        ask.add_response("entfernen", "Gerät entfernen")
        ask.add_response("ich", "Das war ich")
        ask.set_response_appearance("entfernen", Adw.ResponseAppearance.DESTRUCTIVE)
        ask.set_close_response("spaeter")
        ask.set_default_response("spaeter")          # Enter neither removes the device nor says it was you

        def settled():
            with account.lock:
                account.profiles.pop("wiederhergestellt", None)
                account.save()

        def answered(_d, answer):
            self.return_dialog = None
            if answer == "spaeter":
                return
            if self.get_application():
                self.get_application().withdraw_notification(OTHER)
            device = there.get("geraet")
            if answer == "entfernen" and not device:
                self.show_devices()               # which one it is was not to be found out: the list shows them all
                return
            self.worker.do(lambda: (answer == "entfernen" and account.remove_my_device(device), settled()), lambda _r, error: self.show_notice(error))
        ask.connect("response", answered)
        ask.present(self)
        return False

    # ------------------------------------------------------------------------------------------ who is blocked

    def show_blocked_item(self):
        """In the menu only while there is somebody: a deleted conversation leaves no other way to them."""
        account = self.only_lichat() if self.account is not None else None
        wanted = bool(account and account.blocked)
        if wanted == self.blocked_in_menu:
            return
        menu = self.main_menu
        names = [(a := menu.get_item_attribute_value(i, "action", None)) and a.get_string() for i in range(menu.get_n_items())]
        if wanted:
            menu.insert(names.index("win.sicherung") + 1, "Blockierte Personen …", "win.blockierte")
        else:
            menu.remove(names.index("win.blockierte"))
        self.blocked_in_menu = wanted

    def show_blocked(self):
        account = self.only_lichat()
        dialog = self.blocked_dialog = Adw.AlertDialog(heading="Blockierte Personen", body="Von ihnen kommt nichts mehr bei dir an. Sie erfahren es nicht.")
        rows = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE, css_classes=["boxed-list"])

        def row(name):
            shown = account.display(name)
            line = Adw.ActionRow(title=GLib.markup_escape_text(shown), subtitle=GLib.markup_escape_text(name) if name != shown else "")
            free = Gtk.Button(label="Nicht mehr blockieren", css_classes=["flat"], valign=Gtk.Align.CENTER)
            free.update_property([Gtk.AccessibleProperty.LABEL], [f"{shown} nicht mehr blockieren"])

            def done(_r, error):
                if error:
                    free.set_sensitive(True)
                    self.show_notice(error)
                    return
                rows.remove(line)
                self.fill_list()
                if not account.blocked:
                    dialog.force_close()
            free.connect("clicked", lambda *_: (free.set_sensitive(False), self.worker.do(lambda: account.block(name, False), done)))
            line.add_suffix(free)
            rows.append(line)
        for name in sorted(account.blocked, key=lambda n: account.display(n).lower()):
            row(name)
        dialog.set_extra_child(Gtk.ScrolledWindow(child=rows, hscrollbar_policy=Gtk.PolicyType.NEVER, propagate_natural_height=True, max_content_height=320))
        dialog.add_response("fertig", "Fertig")
        self.blocked_rows = rows                 # for the GUI test
        dialog.present(self)
