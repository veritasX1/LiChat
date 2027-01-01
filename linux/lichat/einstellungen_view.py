"""The settings (d5424131): one window with the groups, names and order of the phone, and a search. What there is comes from the window's list
(main_menu): there the parts of LiChat add and remove their entries, each with its action. Here stands only which group it belongs to."""
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gio, GLib, Gtk  # noqa: E402

from .einstellungssuche import ALL, ONLY_HERE, find  # noqa: E402
from .sticker_view import KEEP_LABELS  # noqa: E402

OTHER = "Andere Netze und Funk"
# place → the actions there
ACTIONS = {
    "name": ("name", "bild"), "mitteilungen": ("vorschau", "toene"), "geraete": ("geraete",), "sicherung": ("sicherung",), "darstellung": ("darstellung",), "sehen": ("sehen",),
    "nachrichten": ("lesebestaetigungen", "tippanzeige"), "links": ("linkvorschau",), "sprache": ("sprache_verfaellt",), "fotos": ("fotos_hoch",), "sticker": ("behalten",),
    "status": ("status",), "blockiert": ("blockierte",), "speicher": ("speicher",), "betreiber": ("server",), "updates": ("updates",), "verbindung": ("hintergrund",), "konto": ("kontoloeschen",),
    "fediverse": ("fediverse",), "mastodon": ("mastodon", "einladung"), "server": ("anfragen", "anfragenliste"), "ohnenetz": ("koppler",), "mesh": ("funkgeraet",), "toene": ("kopplungshinweise",),
}
# the order of the phone; what stands in one line here is one list
ORDER = (("name",), ("mitteilungen",), ("geraete", "sicherung"), ("darstellung", "sehen"), ("nachrichten", "links"), ("sprache", "fotos", "sticker"), ("status", "blockiert", "speicher"),
         (OTHER,), ("betreiber", "updates"), ("verbindung",), ("konto",))
OTHERS = (("fediverse", "mastodon"), ("server",), ("ohnenetz",), ("mesh",), ("toene",))
TITLES = {("name",): "Name und Profilbild", ("mitteilungen",): "Mitteilungen", ("nachrichten", "links"): "Nachrichten", ("verbindung",): "Verbindung", ("server",): "Andere Server",
          ("ohnenetz",): "Ohne Netz", ("toene",): "Töne, Licht und Morsen"}
UNDER = {"vorschau": "Ausgeschaltet steht dort nur „Neue Nachricht“."}
IN_MENU = ("rundruf", "kurzbefehle", "ueber", "beenden")          # no settings: they stay in the menu ⋮
PLACES = {p.key: p for p in ALL + ONLY_HERE}


class SettingsUI:
    """Mixed into app.Window."""

    settings_dialog = None

    def small_menu(self):
        menu = Gio.Menu()
        menu.append("Einstellungen …", "win.einstellungen")
        call = Gio.MenuItem.new("Rundruf an alle, die zuhören …", "win.rundruf")
        call.set_attribute_value("hidden-when", GLib.Variant.new_string("action-disabled"))          # „Wege ohne Netz“ switched off: this one, too
        menu.append_item(call)
        for label, action in (("Tastaturkurzbefehle", "kurzbefehle"), ("Über LiChat", "ueber"), ("LiChat beenden", "beenden")):
            menu.append(label, f"win.{action}")
        action = Gio.SimpleAction.new("einstellungen", None)
        action.connect("activate", lambda *_: self.show_settings())
        self.add_action(action)
        return menu

    def settings_there(self):
        """action → what its row says, of all that LiChat offers right now."""
        menu, there = self.main_menu, {}
        for i in range(menu.get_n_items()):
            action, label = (menu.get_item_attribute_value(i, name, None) for name in ("action", "label"))
            if action:
                there[action.get_string().removeprefix("win.")] = label.get_string().removesuffix(" …")
            elif label:                       # the menu below: how long stickers stay
                there["behalten"] = label.get_string()
        return there

    def close_settings(self):
        if self.settings_dialog is not None:
            self.settings_dialog.force_close()

    def show_settings(self):
        if self.settings_dialog is not None or self.account is None:
            return
        self.ask_inviting(self.offer_server)
        search = Gtk.SearchEntry(placeholder_text="Suchen", margin_start=12, margin_end=12, margin_bottom=8)
        search.update_property([Gtk.AccessibleProperty.LABEL], ["Einstellungen durchsuchen"])
        pages = Adw.NavigationView()
        hold = Adw.Bin()
        bar = Adw.ToolbarView(content=hold)
        bar.add_top_bar(Adw.HeaderBar())
        bar.add_top_bar(search)
        pages.add(Adw.NavigationPage(title="Einstellungen", tag="alle", child=bar))
        below = Adw.ToolbarView()
        below.add_top_bar(Adw.HeaderBar())
        pages.add(Adw.NavigationPage(title=OTHER, tag="andere", child=below))
        dialog = self.settings_dialog = Adw.Dialog(title="Einstellungen", content_width=520, content_height=640, child=pages)
        dialog.search, dialog.pages, dialog.hold, dialog.below, dialog.ties, dialog.due = search, pages, hold, below, [], 0
        search.connect("search-changed", lambda *_: self.fill_settings())
        search.connect("stop-search", lambda *_: search.set_text("") if search.get_text() else dialog.close())
        changed = self.main_menu.connect("items-changed", lambda *_: self.settings_changed())
        menu = self.main_menu

        def closed(*_):
            menu.disconnect(changed)
            self.untie_settings(dialog)
            if dialog.due:
                GLib.source_remove(dialog.due)
            self.settings_dialog = None
        dialog.connect("closed", closed)
        self.fill_settings()
        dialog.present(self)

    def settings_changed(self):
        """An entry came or went: drawn once, after all of them."""
        dialog = self.settings_dialog

        def draw():
            dialog.due = 0
            self.fill_settings()
            return False
        if dialog is not None and not dialog.due:
            dialog.due = GLib.idle_add(draw)

    @staticmethod
    def untie_settings(dialog):
        for action, handler in dialog.ties:
            action.disconnect(handler)
        dialog.ties = []

    def fill_settings(self):
        dialog = self.settings_dialog
        if dialog is None:
            return
        self.untie_settings(dialog)
        there = self.settings_there()
        rest = tuple(a for a in there if a not in IN_MENU and all(a not in known for known in ACTIONS.values()))          # nothing gets lost
        typed = dialog.search.get_text()
        page, others = Adw.PreferencesPage(), Adw.PreferencesPage()
        if typed.strip():
            found = find(typed, lambda p: any(a in there for a in ACTIONS.get(p.key, ())), ALL + ONLY_HERE)
            for place in found:
                self.settings_group(page, (place.key,), there, place.name, OTHER if place.other else "")
            if not found:
                nothing = Adw.PreferencesGroup()
                nothing.add(Gtk.Label(label="Nichts gefunden", css_classes=["dim-label"], margin_top=24, accessible_role=Gtk.AccessibleRole.STATUS))
                page.add(nothing)
        else:
            for keys in ORDER:
                if keys != (OTHER,):
                    self.settings_group(page, keys, there, TITLES.get(keys, ""))
                elif any(a in there for line in OTHERS for key in line for a in ACTIONS[key]):
                    group = Adw.PreferencesGroup()
                    group.add(self.settings_row(OTHER, lambda: dialog.pages.push_by_tag("andere")))
                    page.add(group)
            for action in rest:
                group = Adw.PreferencesGroup()
                group.add(self.setting(action, there[action]))
                page.add(group)
        for keys in OTHERS:
            self.settings_group(others, keys, there, TITLES.get(keys, ""))
        dialog.hold.set_child(page)
        dialog.below.set_content(others)

    def settings_group(self, page, keys, there, title, under=""):
        rows = [self.setting(action, there[action]) for key in keys for action in ACTIONS[key] if action in there]
        if not rows:
            return
        server = self.account.info["server"]
        if "verbindung" in keys and server:
            address = Adw.ActionRow(title="Dein Server", css_classes=["property"], subtitle=GLib.markup_escape_text(server), subtitle_selectable=True)
            rows.insert(0, address)
        group = Adw.PreferencesGroup(title=GLib.markup_escape_text(title), description=under or None)
        for row in rows:
            group.add(row)
        page.add(group)

    @staticmethod
    def settings_row(title, clicked, *css):
        row = Adw.ActionRow(title=GLib.markup_escape_text(title), activatable=True, css_classes=list(css))
        row.add_suffix(Gtk.Image(icon_name="go-next-symbolic", accessible_role=Gtk.AccessibleRole.PRESENTATION))
        row.connect("activated", lambda *_: clicked())
        return row

    def setting(self, name, label):
        """The row for one action: a switch, a choice, or what opens more."""
        action, dialog = self.lookup_action(name), self.settings_dialog
        if name == "behalten":
            values = [value for value, _said in KEEP_LABELS]
            row = Adw.ComboRow(title=label, model=Gtk.StringList.new([said for _value, said in KEEP_LABELS]))

            def shown(*_):
                row.set_selected(values.index(action.get_state().get_string()))

            def chosen(*_):
                value = values[row.get_selected()]
                if value != action.get_state().get_string():
                    action.change_state(GLib.Variant.new_string(value))
                    shown()
            shown()
            row.connect("notify::selected", chosen)
        elif action.get_state_type() is not None:
            row = Adw.SwitchRow(title=GLib.markup_escape_text(label), subtitle=UNDER.get(name, ""))

            def shown(*_):
                row.set_active(action.get_state().get_boolean())

            def chosen(*_):
                if row.get_active() != action.get_state().get_boolean():
                    action.change_state(GLib.Variant.new_boolean(row.get_active()))
                    shown()                     # asked first, or refused: it stays as it was
            shown()
            row.connect("notify::active", chosen)
        else:
            row = self.settings_row(label, lambda: action.activate(None), *(["error"] if name == "kontoloeschen" else []))
            row.action = name
            return row
        dialog.ties.append((action, action.connect("notify::state", shown)))
        row.action = name                       # for the GUI test
        return row
