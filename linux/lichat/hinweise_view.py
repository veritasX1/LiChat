"""„Was andere sehen“ (930e680d, Olaf): what a way shows others of this person is said before it is used for the first time, with the real values, and stands on a page
where each way has its own switch, off at first. One state and one text for each. „Abbrechen“: nothing has gone out. A mixin of app.Window; the words: hinweise.py."""
from gi.repository import Adw, Gio, GLib, Gtk

from . import hinweise
from .bluetooth import ADAPTER, BLUEZ

THERE = {"hinweis_vorher": "kopplungshinweise", "linkvorschau": "linkvorschau", "lesebestaetigung": "lesebestaetigungen", "tippen": "tippanzeige"}          # the menu's switches
CALLS = (("direkt", "Direkt"), ("aus", "Aus"))
OPEN = "Noch offen"


def bluetooth_here(then, bus=None):
    """then(name, address): what BlueZ tells whoever is connected (gatt-database.c), and the address it connects with. "" – not known. Nothing is changed or switched on."""
    def got(source, result):
        name = address = ""
        try:
            for interfaces in source.call_finish(result).unpack()[0].values():
                own = interfaces.get(ADAPTER)
                if own and (own.get("Powered") or not name):
                    name = own.get("Alias") or own.get("Name") or ""
                    address = own.get("Address") or "" if own.get("AddressType", "public") == "public" else ""
                    if own.get("Powered"):
                        break
        except (GLib.Error, AttributeError):
            pass
        then(name, address)
    try:
        bus = bus or Gio.bus_get_sync(Gio.BusType.SYSTEM)
    except GLib.Error:
        return then("", "")
    bus.call(BLUEZ, "/", "org.freedesktop.DBus.ObjectManager", "GetManagedObjects", None, None, Gio.DBusCallFlags.NONE, 2000, None, got)


class SeenUI:
    seen_question = seen_page = None
    calls_asked = False               # a call was taken without a choice; asked once it is over

    # ---------------------------------------------------------------- one state for each way

    def way_on(self, id, *here):
        """Switched on, with what is shown now."""
        return (self.settings.get("sichtbar") or {}).get(id) == "an:" + hinweise.shown(id, *here)

    def way_off(self, id):
        """Decided against it: „Rundruf“ goes on without, and does not ask every time."""
        return (self.settings.get("sichtbar") or {}).get(id) == "aus"

    def set_way(self, id, on, *here):
        self.set_setting("sichtbar", (self.settings.get("sichtbar") or {}) | {id: "an:" + hinweise.shown(id, *here) if on else "aus"})
        if not on and id in ("bluetooth", "meshtastic", "rundruf_bluetooth", "rundruf_meshtastic"):
            self.leave_sound()                 # it may be running on this very way

    # ---------------------------------------------------------------- the question before

    def ask_seen(self, heading, text, answers, then, more=None, close="nein"):
        """[answers]: (id, words) in order, the last one suggested. then(id), also for [close]. One question at a time."""
        if self.seen_question is not None:
            return False
        ask = self.seen_question = Adw.AlertDialog(heading=heading, body=text)
        if more:
            further = Gtk.Button(label="Mehr dazu", css_classes=["flat"], halign=Gtk.Align.CENTER)
            further.connect("clicked", lambda _b: (ask.set_body(more), ask.set_extra_child(None)))
            ask.set_extra_child(further)
        for id, words in answers:
            ask.add_response(id, words)
        ask.set_response_appearance(answers[-1][0], Adw.ResponseAppearance.SUGGESTED)
        ask.set_close_response(close)

        def answered(_dialog, answer):
            self.seen_question = None
            then(answer)
        ask.connect("response", answered)
        ask.present(self)
        return True

    def before_way(self, id, go, *here):
        """go() once this way is on: at once, or after „Einschalten“."""
        if self.way_on(id, *here):
            return go()

        def then(answer):
            if answer == "ja":
                self.set_way(id, True, *here)
                go()
        self.ask_seen(hinweise.words()["vorher"], hinweise.text(id, *here), (("nein", "Abbrechen"), ("ja", "Einschalten")), then)
        return None

    def before_bluetooth(self, go):
        cid = self.current
        bluetooth_here(lambda *here: self.current == cid and self.before_way("bluetooth", lambda: self.current == cid and go(), *here))

    def before_radio(self, go):
        cid = self.current
        self.before_way("meshtastic", lambda: self.current == cid and go())

    def before_listening(self, go):
        """go(ways): those of „Rundruf“ that are on. Each is asked for once, and without one it goes on with the others."""
        cid = self.current

        def known(*here):
            asked = ["rundruf_bluetooth"] + ["rundruf_meshtastic"] * bool(self.settings["funkgeraet"])

            def next_one():
                if self.current != cid:
                    return
                id = next((i for i in asked if not self.way_on(i, *here) and not self.way_off(i)), None)
                if id is None:
                    return go([i for i in asked if self.way_on(i, *here)])

                def then(answer):
                    if answer != "spaeter":                          # put away: nothing decided, and nothing begins
                        self.set_way(id, answer == "ja", *here)
                        next_one()
                self.ask_seen(hinweise.words()["vorher"], hinweise.text(id, *here), (("nein", hinweise.say(id, "ohne")), ("ja", "Einschalten")), then, close="spaeter")
            next_one()
        bluetooth_here(known)

    # ---------------------------------------------------------------- calls

    def before_call(self, go):
        how = self.settings["anrufe"]
        if how == "direkt":
            return go()

        def then(answer):
            if answer == "ja":
                self.choose_calls("direkt")
                go()
        self.ask_seen("Anrufe sind ausgeschaltet" if how == "aus" else hinweise.words()["vorher"], hinweise.say("anrufe", "kurz"),
                      (("nein", "Abbrechen"), ("ja", "Einschalten" if how == "aus" else "Anrufen")), then, more=hinweise.say("anrufe"))
        return None

    def choose_calls(self, how):
        self.set_setting("anrufe", how)
        self.phone_visible()

    def ask_calls(self):
        """After the first call that was taken without a choice. „Später“: with the next one it is the same again."""
        self.calls_asked = False
        if self.settings["anrufe"]:
            return
        short, off = hinweise.say("anrufe", "kurz"), "\n\nAus: " + hinweise.say("anrufe", "aus")
        if self.ask_seen(hinweise.say("anrufe", "danach"), short + off, (("spaeter", "Später"), ("aus", "Aus"), ("direkt", "Direkt")),
                         lambda answer: answer != "spaeter" and self.choose_calls(answer), more=hinweise.say("anrufe") + off, close="spaeter"):
            self.present()

    # ---------------------------------------------------------------- documents and updates

    def before_document(self, go):
        """go() once it is decided whether documents keep their name. Several at once: one question for all of them."""
        account = self.phone_account
        if account.file_names is not None:
            return go()
        if self.seen_question is not None:
            if hasattr(self.seen_question, "waiting"):
                self.seen_question.waiting.append(go)
            return None

        def then(answer):
            if answer == "nein":
                return

            def done(_result, error):
                self.show_notice(error)
                if not error:
                    for one in waiting:
                        one()
            self.worker.do(lambda: account.set_file_names(answer == "mit"), done)
        waiting = [go]
        self.ask_seen("Dateiname mitsenden?", f"{hinweise.say('dateien')} {hinweise.say('dateien', 'ohne_text')}",
                      (("nein", "Abbrechen"), ("mit", hinweise.say("dateien", "mit")), ("ohne", hinweise.say("dateien", "ohne"))), then)
        self.seen_question.waiting = waiting
        return None

    def ask_updates(self):
        """Once. Until it is answered nobody is asked for a newer version – except where LiChat has done so all along."""
        if self.updates is None or self.separate or self.settings["updates_gefragt"]:
            return False

        def then(answer):
            if answer != "spaeter":
                self.set_updates(answer == "ja")
        self.ask_seen(hinweise.say("updates", "frage"), hinweise.say("updates"), (("nein", "Nicht suchen"), ("ja", "Suchen")), then, close="spaeter")
        return False

    # ---------------------------------------------------------------- the page

    def show_seen(self):
        if self.seen_page is not None:
            return
        page = Adw.PreferencesPage(description=hinweise.words()["kopf"])
        dialog = self.seen_page = Adw.Dialog(title=hinweise.words()["seite"], content_width=560, content_height=680)
        view = Adw.ToolbarView(content=page)
        view.add_top_bar(Adw.HeaderBar())
        dialog.set_child(view)
        dialog.rows, follow = {}, []

        def closed(*_):
            self.seen_page = None
            for action, handler in follow:
                action.disconnect(handler)
        dialog.connect("closed", closed)

        def known(*here):
            if self.seen_page is not dialog:
                return
            for part in hinweise.words()["abschnitte"]:
                group = Adw.PreferencesGroup(title=part["titel"])
                for one in part["zeilen"]:
                    says = hinweise.text(one["id"], *here)
                    if says is None or one["id"] == "updates" and self.updates is None:
                        continue
                    row = dialog.rows[one["id"]] = self.seen_row(one, says, here, follow)
                    group.add(row)
                page.add(group)
        bluetooth_here(known)
        dialog.present(self)

    def seen_row(self, one, says, here, follow):
        id, choice = one["id"], one["wahl"]
        look = {"title": one["titel"], "subtitle": says, "use_markup": False}
        if choice == "schalter":
            row = Adw.SwitchRow(active=self.way_on(id, *here), **look)
            row.connect("notify::active", lambda *_: self.set_way(id, row.get_active(), *here))
        elif id == "updates":
            row = Adw.SwitchRow(active=bool(self.settings["updates"]), **look)
            row.connect("notify::active", lambda *_: self.set_updates(row.get_active()))
        elif choice == "vorhanden":
            action = self.lookup_action(THERE[id])
            row = Adw.SwitchRow(active=action.get_state().get_boolean(), sensitive=action.get_enabled(), **look)

            def turned(*_):
                """The menu's own switch does it, and says how it went."""
                if row.get_active() != action.get_state().get_boolean():
                    action.change_state(GLib.Variant.new_boolean(row.get_active()))
                    if id == "linkvorschau" and row.get_active() and not action.get_state().get_boolean():
                        row.set_active(False)                       # it asks first; on once that is answered
            row.connect("notify::active", turned)
            follow.append((action, action.connect("notify::state", lambda *_: row.set_active(action.get_state().get_boolean()))))
        elif choice == "anrufe":
            row = self.seen_choice(look, CALLS, self.settings["anrufe"], self.choose_calls, lambda how: says + ("\n\nAus: " + one["aus"] if how == "aus" else ""))
        elif choice == "dateinamen":
            now = self.phone_account.file_names

            def names(how):
                self.worker.do(lambda: self.phone_account.set_file_names(how == "mit"), lambda _r, error: self.show_notice(error))
            row = self.seen_choice(look, (("mit", one["mit"]), ("ohne", one["ohne"])), None if now is None else "mit" if now else "ohne", names,
                                   lambda how: says + (" " + one["ohne_text"] if how == "ohne" else ""))
        else:
            row = Adw.ActionRow(**look)
            if id == "name":
                change = Gtk.Button(label="Ändern", valign=Gtk.Align.CENTER, action_name="win.name")
                row.add_suffix(change)
        return row

    @staticmethod
    def seen_choice(look, choices, now, chosen, says):
        """One of several, below its words; „Noch offen“ as long as nothing is chosen."""
        ids = [None] * (now is None) + [id for id, _ in choices]
        row = Adw.ComboRow(model=Gtk.StringList.new([OPEN] * (now is None) + [words for _, words in choices]), **look)
        whole = Gtk.SignalListItemFactory()          # what is chosen, in full: beside long words the usual one was cut to „Dir…“
        whole.connect("setup", lambda _f, item: item.set_child(Gtk.Label(xalign=1)))
        whole.connect("bind", lambda _f, item: item.get_child().set_label(item.get_item().get_string()))
        row.set_list_factory(row.get_factory())
        row.set_factory(whole)
        row.set_selected(ids.index(now))
        row.set_subtitle(says(now))

        def picked(*_):
            how = ids[row.get_selected()]
            if how is not None:
                row.set_subtitle(says(how))
                chosen(how)
        row.connect("notify::selected", picked)
        return row
