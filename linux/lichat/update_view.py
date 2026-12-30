"""Updates with one tap (04a000e4) in the window: „Softwareupdate …“ in the menu, a card over the conversations while it goes on, the notification
„LiChat 1.0.x ist bereit“. The same words and the same course as on Android; the work is in update.py."""
import threading

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gio, GLib, Gtk, Pango  # noqa: E402

from . import VERSION, hinweise, update  # noqa: E402

NOTE = "lichat-update"
MENU = "Softwareupdate …"
PREVIEWS = "Vorschau-Versionen kommen früher und können noch Fehler haben. Schaltest du das aus, behältst du deine Version, bis eine neuere fertige erscheint."


class Shown(Gtk.Box):
    """What goes on and how far it is, or what went wrong."""

    def __init__(self):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.says = Gtk.Label(xalign=0, wrap=True, natural_wrap_mode=Gtk.NaturalWrapMode.WORD, max_width_chars=52)
        self.bar = Gtk.ProgressBar()
        self.append(self.says)
        self.append(self.bar)

    def show(self, state):
        going = state.phase != update.REST
        self.says.set_label(update.words(state) if going else state.error or "")
        self.bar.set_visible(going)
        share = 1.0 if state.phase in (update.INSTALLING, update.APP_BUSY) else state.loaded / state.total if state.total else 0.0
        self.bar.set_fraction(min(1.0, share))
        self.bar.update_property([Gtk.AccessibleProperty.LABEL], [self.says.get_label()])


class Command(Gtk.Box):
    """A command to copy, and nothing to type."""

    def __init__(self, command=""):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.says = Gtk.Label(xalign=0, wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR, max_width_chars=48, selectable=True, focusable=False, css_classes=["monospace", "lichat-update-command"])
        self.button = Gtk.Button(css_classes=["pill"], halign=Gtk.Align.START)
        self.button.connect("clicked", lambda b: (b.get_clipboard().set(self.says.get_label()), b.set_label("Befehl kopiert")))
        self.append(self.says)
        self.append(self.button)
        self.show(command)

    def show(self, command):
        self.set_visible(bool(command))
        if command != self.says.get_label() or not command:
            self.button.set_label("Befehl kopieren")
        self.says.set_label(command or "")


class UpdateUI:
    """Part of the window."""

    updates = None                     # update.Update, one per process
    update_dialog = update_status = None

    def updates_setup(self):
        """From show_main, when the menu stands."""
        if self.updates is None:
            self.updates = self.make_updates()
            if self.updates is None:
                return
            net = Gio.NetworkMonitor.get_default()

            def network(*_):
                self._online, self._free = net.get_network_available(), net.get_network_available() and not net.get_network_metered()
                if self._online:
                    self.updates.net.set()
            network()
            net.connect("network-changed", network)
            self._net = net
            failed = update.failed_start(self.updates.folder)
            if failed is not None:
                self.updates.set(error=f"LiChat {failed} ließ sich auf diesem Rechner nicht starten. Die bisherige Version läuft weiter.".replace("  ", " "))
            if not self.separate:              # a team account beside mine looks only when it is asked
                threading.Thread(target=self.updates.by_itself, args=(lambda: bool(self.settings["updates"]), lambda *found: GLib.idle_add(self.update_ready, *found)), daemon=True).start()
        action = Gio.SimpleAction.new("updates", None)
        action.connect("activate", lambda *_: self.show_updates())
        self.add_action(action)
        names = [(a := self.main_menu.get_item_attribute_value(i, "action", None)) and a.get_string() for i in range(self.main_menu.get_n_items())]
        self.main_menu.insert(names.index("win.ueber"), MENU, "win.updates")
        self.update_moved()

    def make_updates(self):
        found = update.Update(watch=lambda _state: GLib.idle_add(self.update_moved), online=lambda: self._online, free=lambda: self._free,
                              busy=self.update_must_wait, restart=lambda offer: GLib.idle_add(self.update_restart, offer),
                              previews=lambda: bool(self.settings["updates_vorschau"]))
        return found if found.possible else None

    # ------------------------------------------------------------------------------------------ over the conversations

    def update_over(self, below):
        """The whole window with the card above it."""
        self.update_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, visible=False, halign=Gtk.Align.CENTER, valign=Gtk.Align.START, margin_top=56,
                                   width_request=360, css_classes=["lichat-update-card"])
        self.update_shown = Shown()
        self.update_card.append(self.update_shown)
        self.update_command = Command()
        self.update_card.append(self.update_command)
        self.update_buttons = Gtk.Box(spacing=6, halign=Gtk.Align.END)
        for label, job in (("Schließen", lambda *_: self.updates.set(error=None)), ("Noch einmal", lambda *_: self.updates.go())):
            button = Gtk.Button(label=label, css_classes=["flat"])
            button.connect("clicked", job)
            self.update_buttons.append(button)
        self.update_card.append(self.update_buttons)
        over = Gtk.Overlay(child=below)
        over.add_overlay(self.update_card)
        return over

    def update_moved(self):
        """The state has changed: the card, or the open dialog."""
        if self.updates is None:
            return False
        state = self.updates.state
        if self.update_dialog is not None:
            self.update_draw()
        self.update_card.set_visible(self.update_dialog is None and (state.phase != update.REST or state.error is not None))
        self.update_buttons.set_visible(state.phase == update.REST)
        self.update_shown.show(state)
        self.update_command.show(state.command)
        return False

    # ------------------------------------------------------------------------------------------ „Softwareupdate“

    def set_updates(self, on):
        self.set_setting("updates", on)
        self.set_setting("updates_gefragt", True)
        if on:
            self.updates.net.set()

    def set_previews(self, on):
        """486923f5. Off: a preview on offer goes at once, and what the notification says of it."""
        self.set_setting("updates_vorschau", on)
        offer = self.updates.state.offer
        if not on and offer is not None and offer.grade == update.PREVIEW:
            self.get_application().withdraw_notification(NOTE)
        self.update_status = None
        self.updates.switched()
        self.update_moved()
        if self.separate and self.settings["updates"]:             # nobody looks there by itself
            self.update_search(quiet=True)

    def show_updates(self):
        dialog = Adw.Dialog(title="Softwareupdate", follows_content_size=True)          # else the switch just turned rolls out of sight
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18, margin_start=18, margin_end=18, margin_top=6, margin_bottom=24)
        switch = Adw.SwitchRow(title="Automatisch nach Updates suchen", active=bool(self.settings["updates"]))

        switch.connect("notify::active", lambda *_: self.set_updates(switch.get_active()))
        early = Adw.SwitchRow(title="Vorschau-Versionen anbieten", active=bool(self.settings["updates_vorschau"]))
        early.connect("notify::active", lambda *_: self.set_previews(early.get_active()))
        group = Adw.PreferencesGroup(description=f"LiChat {VERSION}{' Vorschau' if update.preview_runs(self.updates.folder) else ''}. Fragt nur lisoftware.de nach der neuesten Version, ohne Kennung oder Gerätedaten. "
                                                 "Installiert wird erst, wenn du es antippst.\n\n" + PREVIEWS + "\n\n" + hinweise.say("updates"))
        group.add(switch)
        group.add(early)
        self.update_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, css_classes=["card", "lichat-update-box"])
        page.append(self.update_box)
        page.append(group)
        view = Adw.ToolbarView(content=Gtk.ScrolledWindow(child=Adw.Clamp(child=page, maximum_size=460, tightening_threshold=460), propagate_natural_height=True, propagate_natural_width=True, hscrollbar_policy=Gtk.PolicyType.NEVER))
        view.add_top_bar(Adw.HeaderBar())
        dialog.set_child(view)
        self.update_dialog, self.update_status, self._update_drawn = dialog, None, None

        def closed(*_):
            self.update_dialog = None
            self.update_moved()
        dialog.connect("closed", closed)
        self.update_moved()
        dialog.present(self)
        if self.settings["updates"] and self.updates.state.offer is None and self.updates.state.phase == update.REST:
            self.update_search(quiet=True)

    def update_search(self, quiet=False):
        """„Jetzt nach Update suchen“, with the answer right there."""
        if not quiet:
            self.update_status = "Suche nach Update …"
            self.updates.set(error=None)
            self.update_draw()

        def done(offer, error):
            if not quiet:
                self.update_status = "Keine Verbindung zu lisoftware.de" if error else None if offer else f"LiChat {VERSION} ist aktuell."
            self.update_moved()
        from .app import Worker
        Worker.wait(self.updates.search, done)

    def update_draw(self):
        state, box = self.updates.state, self.update_box
        looks = (state.offer, state.ready, state.phase != update.REST, state.error, self.update_status)
        if looks != self._update_drawn:                   # while it only gets further the parts stay
            self._update_drawn = looks
            while child := box.get_first_child():
                box.remove(child)
            self.update_going = None
            text = lambda label, *styles: Gtk.Label(label=label, xalign=0, wrap=True, natural_wrap_mode=Gtk.NaturalWrapMode.WORD, css_classes=list(styles))
            if state.offer is not None:
                box.append(text(f"LiChat {state.offer.version}", "heading"))
                box.append(text(update.kind_words(self.updates.version, state.offer), "dim-label"))
                for line in state.offer.news:
                    box.append(text(f"• {line}", "dim-label"))
            if state.error:
                box.append(text(state.error, *([] if state.command else ["error"])))
                if state.command:
                    box.append(Command(state.command))
            if state.phase != update.REST:
                self.update_going = Shown()
                box.append(self.update_going)
            elif state.offer is not None:
                label = "Noch einmal" if state.error else "Installieren" if state.ready else f"Laden und installieren ({update.mb(state.offer.size)})"
                button = Gtk.Button(label=label, css_classes=["suggested-action", "pill"], margin_top=6)
                button.connect("clicked", lambda *_: self.updates.go())
                box.append(button)
            else:
                button = Gtk.Button(label="Jetzt nach Update suchen", css_classes=["pill"], sensitive=self.update_status != "Suche nach Update …")
                button.connect("clicked", lambda *_: self.update_search())
                box.append(button)
                if self.update_status:
                    label = text(self.update_status, "dim-label")
                    label.set_xalign(0.5)
                    box.append(label)
        if self.update_going is not None:
            self.update_going.show(state)

    # ------------------------------------------------------------------------------------------ notification and restart

    def update_ready(self, offer, ready):
        """Once per version when it is there, and quietly once more when it is fetched after all."""
        said = "update_gesagt_vorschau" if offer.grade == update.PREVIEW else "update_gesagt"          # per kind: a stable one may have the lower number
        told = self.settings.get(said) or [0, 0]
        if not self.updates.wanted(offer) or told[1] >= offer.code or not ready and told[0] >= offer.code or self.updates.state.phase != update.REST:
            return False
        note = Gio.Notification.new(f"LiChat {offer.name} ist {'bereit' if ready else 'da'}")
        text = "Tippen zum Installieren." if ready else f"Tippen zum Laden und Installieren ({update.mb(offer.size)})."
        note.set_body("\n".join([text, *(f"• {line}" for line in offer.news)]))
        note.set_default_action("app.update")
        if told[0] >= offer.code:
            note.set_priority(Gio.NotificationPriority.LOW)
        self.get_application().send_notification(NOTE, note)
        self.set_setting(said, [offer.code, offer.code if ready else told[1]])
        return False

    def update_from_note(self):
        """The one tap."""
        if self.updates is not None and self.account is not None:
            self.get_application().withdraw_notification(NOTE)
            self.present()
            self.updates.go()

    def update_must_wait(self):
        """Asked from the update's thread; the window answers on its own."""
        answer, there = [True], threading.Event()

        def look():
            try:
                answer[0] = self.update_in_the_way()
            finally:
                there.set()
            return False
        GLib.idle_add(look)
        there.wait(10)
        return answer[0]

    def update_in_the_way(self):
        """Like in_the_middle; „Softwareupdate“ itself does not count, what goes up by itself does."""
        account = getattr(self.account, "lichat", self.account)
        dialog = self.get_visible_dialog()
        return bool(getattr(account, "uploads", None) or self.backup_doing) or (self.busy_with_something() or dialog is not None and dialog is not self.update_dialog)

    def update_restart(self, offer):
        """Everything is in place. What is typed and where one was stays; main() starts the new version."""
        if self.update_in_the_way():
            GLib.timeout_add(500, self.update_restart, offer)
            return False
        if getattr(self, "_draft_timer", None):
            GLib.source_remove(self._draft_timer)
            self._draft_timer = None
        if self.current is not None and not getattr(self, "editing", None):
            self.account.set_draft(self.current, self.input.get_text())
        self.set_setting("nach_update", {"version": offer.version, "gespraech": self.current, "offen": self.get_visible()})
        app = self.get_application()
        app.again = True
        self.updates.end()
        self.quit_all()
        return False

    def update_done(self):
        """The first start afterwards: back where one was, and „LiChat wurde aktualisiert“."""
        before = self.settings.get("nach_update")
        if not isinstance(before, dict):
            return
        self.settings.pop("nach_update")
        self.set_setting("update_gesagt", self.settings.get("update_gesagt") or [0, 0])
        if before.get("gespraech") in self.account.chats:
            self.open_chat(before["gespraech"])
        if before.get("version") == VERSION:
            note = Gio.Notification.new("LiChat wurde aktualisiert")
            note.set_body(f"Version {VERSION}.")
            self.get_application().send_notification(NOTE, note)
