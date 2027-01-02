"""Status for 24 hours on Ubuntu (7fb41993, docs/STATUS.md) – the window's part: the row of rings above the conversations, looking at
one, making one, who sees it, the settings. The core is status.py.

No sound, no notification, no counter. At the end of a person's statuses it closes; the next person only comes on a key or a click."""

import mimetypes
import os
import secrets
import time
from pathlib import Path

from gi.repository import Adw, Gdk, Gio, GLib, Gtk, Pango

from . import bilder, klartext, textur
from .account import LiChatError
from .player import Player
from .photo_view import MarkupWindow
from .status import CLIP_S, TEXT_MAX, first_picture, prepare_clip
from .sticker_view import hang, menu_key

STYLES = (("blau", "Blau"), ("gruen", "Grün"), ("orange", "Orange"), ("rosa", "Rosa"), ("lila", "Lila"), ("grau", "Grau"))
SHOWN_S = 6.0          # a photo or a short text; a long one gets more
TICK_MS = 50
HONEST = "Nach 24 Stunden verschwindet der Status bei allen wieder. Bildschirmfotos kann LiChat nicht verhindern."


def ago(seconds):
    minutes = int(seconds // 60)
    return "gerade eben" if minutes < 1 else f"vor {minutes} Min." if minutes < 60 else f"vor {minutes // 60} Std."


def style_of(name):
    return "lichat-status-" + (name if name in dict(STYLES) else "blau")


class StatusUI:
    status_viewer = status_maker = status_in_menu = None

    # ------------------------------------------------------------------------------------------ the row

    def make_status_row(self):
        self.status_box = Gtk.Box(spacing=4, margin_start=8, margin_end=8, margin_bottom=4)
        self.status_row = Gtk.ScrolledWindow(child=self.status_box, vscrollbar_policy=Gtk.PolicyType.NEVER, hscrollbar_policy=Gtk.PolicyType.EXTERNAL, visible=False)
        self.status_settings = Gio.SimpleAction.new("status", None)
        self.status_settings.connect("activate", lambda *_: self.show_status_settings())
        self.add_action(self.status_settings)
        self.status_minute = GLib.timeout_add_seconds(60, self.status_tidy)          # what is over leaves the row by itself
        self.connect("destroy", lambda *_: self.status_minute and GLib.source_remove(self.status_minute))
        return self.status_row

    def status_tidy(self):
        if self.status_row.get_visible():
            there = [self.account.username] + self.account.status_people_with()
            if [c.status_name for c in children(self.status_box)] != there or not self.account.my_statuses() and self.status_box.get_first_child().status_there:
                self.fill_status_row()
        return True

    def fill_status_row(self):
        account = self.account
        if account.profiles.get("status_server") and not self.status_in_menu:
            actions = [(a := self.main_menu.get_item_attribute_value(i, "action", None)) and a.get_string() for i in range(self.main_menu.get_n_items())]      # the menu „Eigene Sticker behalten“ has none
            at = actions.index("win.koppler")
            self.main_menu.insert(at, "Status …", "win.status")
            self.status_in_menu = True
        shown = account.status_shown and self.filter == "alle" and not self.search.get_text().strip()
        self.status_row.set_visible(shown)
        while (child := self.status_box.get_first_child()) is not None:
            self.status_box.remove(child)
        if not shown:
            return
        mine = account.my_statuses()
        self.status_box.append(self.status_cell(account.username, "Mein Status", "lichat-status-seen" if mine else None, bool(mine)))
        for name in account.status_people_with():
            seen = all(s.get("gesehen") for s in account.statuses_of(name))
            self.status_box.append(self.status_cell(name, account.display(name).split(" ")[0], "lichat-status-seen" if seen else "lichat-status-new", True))

    def status_cell(self, name, label, ring, there):
        from .app import avatar
        account, mine = self.account, name == self.account.username
        frame = Gtk.Box(css_classes=["lichat-status-ring"] + ([ring] if ring else []), halign=Gtk.Align.CENTER)
        frame.append(avatar(account.display(name), 44, unb(account.profiles.get("me")) if mine else account.picture(name)))
        face = Gtk.Overlay(child=frame, halign=Gtk.Align.CENTER)
        if mine:
            plus = Gtk.Button(icon_name="list-add-symbolic", css_classes=["lichat-status-plus"], halign=Gtk.Align.END, valign=Gtk.Align.END, tooltip_text="Neuer Status")
            plus.update_property([Gtk.AccessibleProperty.LABEL], ["Neuer Status"])
            plus.connect("clicked", lambda *_: self.make_status())
            face.add_overlay(plus)
        cell = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        cell.append(face)
        cell.append(Gtk.Label(label=label, css_classes=["lichat-pin-name"], ellipsize=Pango.EllipsizeMode.END, max_width_chars=11))
        button = Gtk.Button(child=cell, css_classes=["flat", "lichat-status-cell"], tooltip_text=label if mine else account.display(name))
        button.status_name, button.status_there = name, there
        said = label if mine else f"Status von {account.display(name)}" + ("" if ring == "lichat-status-seen" else ", neu")
        button.update_property([Gtk.AccessibleProperty.LABEL], [said])
        button.connect("clicked", lambda *_: self.look_at_status(name) if there else self.make_status())
        if not mine:
            right = Gtk.GestureClick(button=3)
            right.connect("pressed", lambda gesture, *_: self.status_menu(gesture.get_widget(), name))
            button.add_controller(right)
            menu_key(button, lambda keys: self.status_menu(keys.get_widget(), name))
        return button

    def status_menu(self, widget, name, after=None):
        popover = Gtk.Popover()
        item = Gtk.Button(label=f"Status von {self.account.display(name)} nicht mehr zeigen", css_classes=["flat"])
        item.connect("clicked", lambda *_: (popover.popdown(), after and after(), self.worker.do(lambda: self.account.mute_status(name), lambda _r, error: (self.show_notice(error), self.fill_list()))))
        popover.set_child(item)
        hang(popover, widget)
        popover.popup()

    # ------------------------------------------------------------------------------------------ looking

    def look_at_status(self, name):
        if self.status_viewer is None:
            StatusViewer(self, name)

    # ------------------------------------------------------------------------------------------ making

    def make_status(self):
        if self.status_maker is not None:
            return
        if not self.account.status_people():
            self.status_says("Noch niemand da", "Einen Status sehen Personen, mit denen du schon ein Einzelgespräch hast. Schreib erst jemandem.")
            return
        StatusMaker(self)

    def status_says(self, heading, body):
        dialog = Adw.AlertDialog(heading=heading, body=body)
        dialog.add_response("ok", "OK")
        dialog.present(self)
        self.status_said = dialog

    def choose_audience(self, parent, done=None):
        """Who sees mine – kept until changed."""
        account = self.account
        now = account.status_choice or {"art": "alle", "namen": []}
        dialog = Adw.AlertDialog(heading="Wer sieht deinen Status?", body="Gilt für neue Status, bis du es änderst. Die anderen erfahren nicht, wen du ausgewählt hast.")
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        first, ways = None, {}
        for kind, label in (("alle", "Alle meine Einzelgespräche"), ("ausser", "Alle außer …"), ("nur", "Nur …")):
            ways[kind] = Gtk.CheckButton(label=label, group=first, active=now["art"] == kind)
            first = first or ways[kind]
            box.append(ways[kind])
        people = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, margin_start=20)
        chosen, checks = set(now["namen"]), {}
        for name in sorted(account.status_people(), key=lambda n: account.display(n).lower()):
            shown = account.display(name)
            checks[name] = Gtk.CheckButton(label=shown if shown == name else f"{shown} ({name})", active=name in chosen)
            people.append(checks[name])
        scroll = Gtk.ScrolledWindow(child=people, max_content_height=260, propagate_natural_height=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
        box.append(scroll)
        dialog.set_extra_child(box)
        dialog.add_response("abbrechen", "Abbrechen")
        dialog.add_response("ok", "Übernehmen")
        dialog.set_response_appearance("ok", Adw.ResponseAppearance.SUGGESTED)

        def kind():
            return next((k for k, w in ways.items() if w.get_active()), "alle")          # none for a moment while changing

        def look(*_):
            picked = [n for n, c in checks.items() if c.get_active()]
            scroll.set_visible(kind() != "alle")
            left = len(checks) - len(picked) if kind() == "ausser" else len(picked)
            dialog.set_response_enabled("ok", kind() == "alle" or left > 0)
        for widget in (*ways.values(), *checks.values()):
            widget.connect("toggled", look)
        look()

        def answered(_d, answer):
            if answer != "ok":
                return
            way, names = kind(), [n for n, c in checks.items() if c.get_active()] if kind() != "alle" else []
            self.worker.do(lambda: account.set_status_choice(way, names), lambda _r, error: (self.show_notice(error), done and done()))
        dialog.connect("response", answered)
        dialog.present(parent)
        self.audience_dialog = (dialog, ways, checks)

    def audience_text(self):
        choice, count = self.account.status_choice or {"art": "alle"}, len(self.account.status_audience())
        people = "1 Person" if count == 1 else f"{count} Personen"
        names = sorted(map(self.account.display, self.account.status_audience()), key=str.lower)
        some = "Nur " + (" und " if count == 2 else ", ").join(names[:2]) + (f" und {count - 2} weitere" if count > 2 else "") if names else f"Nur … ({people})"
        return {"alle": f"Alle ({people})", "ausser": f"Alle außer … ({people})", "nur": some}[choice["art"]]

    # ------------------------------------------------------------------------------------------ settings

    def show_status_settings(self):
        account = self.account
        dialog = Adw.AlertDialog(heading="Status", body="Fotos, kurze Clips und Texte, die nach 24 Stunden verschwinden. Ist Status aus, lädt LiChat keine und löscht die gespeicherten.")
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        switch = Gtk.Switch(active=account.status_wanted, valign=Gtk.Align.CENTER)
        line = Gtk.Box(spacing=8)
        line.append(Gtk.Label(label="Status verwenden", xalign=0, hexpand=True))
        line.append(switch)
        box.append(line)
        rest = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        box.append(rest)
        dialog.set_extra_child(box)
        dialog.add_response("fertig", "Fertig")

        def fill(*_):
            while (child := rest.get_first_child()) is not None:
                rest.remove(child)
            self.fill_list()
            if not account.status_wanted:
                return
            line = Gtk.Box(spacing=8)
            line.append(Gtk.Label(label="Wer sieht meinen Status?", xalign=0, hexpand=True))
            who = Gtk.Button(label=self.audience_text(), css_classes=["flat"])
            who.connect("clicked", lambda *_: self.choose_audience(dialog, fill))
            line.append(who)
            rest.append(line)
            for name in account.status_muted:
                line = Gtk.Box(spacing=8)
                line.append(Gtk.Label(label=f"Ausgeblendet: {account.display(name)}", xalign=0, hexpand=True, wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR))
                again = Gtk.Button(label="Wieder zeigen", css_classes=["flat"])
                again.connect("clicked", lambda _b, n=name: self.worker.do(lambda: account.mute_status(n, False), fill))
                line.append(again)
                rest.append(line)

        def turned(_switch, on):
            def turn(keep=False):
                self.worker.do(lambda: account.set_status_wanted(on, keep), lambda _r, error: (self.show_notice(error), fill()))
            if on or not account.my_statuses():
                turn()
                return False
            ask = Adw.AlertDialog(heading="Deine laufenden Status löschen?", body="Sonst bleiben sie für die anderen bis zum Ablauf sichtbar.")
            ask.add_response("behalten", "Behalten")
            ask.add_response("loeschen", "Löschen")
            ask.set_response_appearance("loeschen", Adw.ResponseAppearance.DESTRUCTIVE)
            ask.set_default_response("behalten")
            ask.set_close_response("nichts")

            def answered(_d, answer):
                if answer in ("behalten", "loeschen"):
                    turn(answer == "behalten")
                    return
                switch.handler_block(turning)            # Esc: nothing was decided, Status stays on
                switch.set_active(True)
                switch.handler_unblock(turning)
            ask.connect("response", answered)
            ask.present(dialog)
            self.status_ask = ask
            return False
        turning = switch.connect("state-set", turned)
        fill()
        dialog.present(self)
        self.status_dialog = (dialog, switch, rest)


def unb(picture):
    from .account import unb64
    return unb64(picture) if picture else None


class StatusViewer:
    """One person's statuses, one after the other, over the window. ← → turn, the space bar holds, Esc closes."""

    def __init__(self, win, name):
        self.win, self.account = win, win.account
        self.name, self.at, self.content, self.media, self.file = None, 0, None, None, None
        self.held, self.passed, self.lasts, self.turn, self.timer = set(), 0.0, SHOWN_S, 0, 0
        win.status_viewer = self
        self.order = [c.status_name for c in children(win.status_box) if c.status_name != self.account.username]       # stays while this is open
        self.dialog = Adw.Dialog(title="Status", content_width=520, content_height=760)
        self.dialog.connect("closed", self.closed)
        view = Gtk.Overlay(css_classes=["lichat-status-view"], overflow=Gtk.Overflow.HIDDEN)
        self.stage = Gtk.Box(hexpand=True, vexpand=True)
        view.set_child(self.stage)
        top = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, valign=Gtk.Align.START, css_classes=["lichat-status-top"])
        self.bars = Gtk.Box(spacing=4, homogeneous=True)
        top.append(self.bars)
        line = Gtk.Box(spacing=8)
        self.face = Gtk.Box(valign=Gtk.Align.CENTER)
        line.append(self.face)
        words = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True, valign=Gtk.Align.CENTER)
        self.who = Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END, css_classes=["lichat-name"])
        self.when = Gtk.Label(xalign=0, css_classes=["lichat-status-time"])
        words.append(self.who)
        words.append(self.when)
        line.append(words)

        def tool(icon, label, job):
            button = Gtk.Button(icon_name=icon, css_classes=["circular", "lichat-status-tool"], tooltip_text=label, valign=Gtk.Align.CENTER)
            button.update_property([Gtk.AccessibleProperty.LABEL], [label])
            button.connect("clicked", job)
            return button
        self.pause = tool("media-playback-pause-symbolic", "Anhalten", lambda *_: self.hold("taste", "taste" not in self.held))
        self.more = tool("view-more-symbolic", "Mehr", lambda button: win.status_menu(button, self.name, self.dialog.close))
        for button in (self.pause, self.more, tool("window-close-symbolic", "Schließen", lambda *_: self.dialog.close())):
            line.append(button)
        top.append(line)
        view.add_overlay(top)
        for step, icon, label, side in ((-1, "go-previous-symbolic", "Zurück", Gtk.Align.START), (1, "go-next-symbolic", "Weiter", Gtk.Align.END)):
            button = tool(icon, label, lambda _b, s=step: self.go(s))
            button.set_halign(side)
            button.set_margin_start(10)
            button.set_margin_end(10)
            view.add_overlay(button)
        bottom = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, valign=Gtk.Align.END, css_classes=["lichat-status-bottom"])
        self.caption = Gtk.Label(wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR, css_classes=["lichat-status-caption"], lines=8, ellipsize=Pango.EllipsizeMode.END, visible=False)
        bottom.append(self.caption)
        self.answer = Gtk.Entry(css_classes=["lichat-status-answer"], placeholder_text="Antworten", max_length=2000)
        self.answer.connect("activate", lambda *_: self.reply())
        self.answer.connect("changed", lambda e: self.hold("antwort", bool(e.get_text())))
        bottom.append(self.answer)
        self.mine = Gtk.Box(spacing=8)
        self.seen_by = Gtk.Button(css_classes=["lichat-status-tool"], hexpand=True)
        self.seen_by.connect("clicked", lambda *_: self.show_viewers())
        self.mine.append(self.seen_by)
        self.mine.append(tool("user-trash-symbolic", "Status löschen", lambda *_: self.ask_delete()))
        bottom.append(self.mine)
        view.add_overlay(bottom)
        press = Gtk.GestureClick()
        press.connect("pressed", lambda *_: self.hold("maus", True))
        press.connect("released", lambda *_: self.hold("maus", False))
        press.connect("cancel", lambda *_: self.hold("maus", False))
        self.stage.add_controller(press)
        keys = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        keys.connect("key-pressed", self.key)
        view.add_controller(keys)
        self.view = view
        view.set_focusable(True)
        self.dialog.set_child(view)
        self.dialog.set_focus(view)
        self.person(name)
        self.dialog.present(win)

    # what there is

    def listed(self):
        return self.account.my_statuses() if self.name == self.account.username else self.account.statuses_of(self.name)

    def person(self, name, last=False):
        from .app import avatar
        account, self.name = self.account, name
        mine, all_ = name == account.username, None
        all_ = self.listed()
        while (child := self.face.get_first_child()) is not None:
            self.face.remove(child)
        self.face.append(avatar(account.display(name), 32, unb(account.profiles.get("me")) if mine else account.picture(name)))
        self.who.set_label("Mein Status" if mine else account.display(name))
        self.answer.set_text("")
        self.answer.set_visible(not mine)
        self.more.set_visible(not mine)
        self.mine.set_visible(mine)
        fresh = next((i for i, s in enumerate(all_) if not mine and not s.get("gesehen")), 0)
        self.show(len(all_) - 1 if last else fresh)

    def show(self, at):
        self.stop()
        all_ = self.listed()
        if not all_:
            self.dialog.close()
            return
        self.at = min(max(at, 0), len(all_) - 1)
        self.id, status = all_[self.at]["id"], all_[self.at]
        while (child := self.bars.get_first_child()) is not None:
            self.bars.remove(child)
        for i in range(len(all_)):
            self.bars.append(Gtk.ProgressBar(css_classes=["lichat-status-bar"], fraction=1.0 if i < self.at else 0.0))
        self.when.set_label(ago(self.account.status_now() - status["at"]))
        self.caption.set_visible(False)
        spinner = Gtk.Spinner(spinning=True, width_request=32, height_request=32, hexpand=True, halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER)
        self.put(spinner)
        if self.name == self.account.username:
            count = len(status["gesehen"])
            self.seen_by.set_label(f"Gesehen von {count}" if self.account.read_receipts else "Wer es sieht")
        self.turn += 1
        turn, name, id_, account = self.turn, self.name, self.id, self.account

        def loaded(content, error):
            if turn != self.turn:
                return
            if error:
                self.put(Gtk.Label(label=str(error), wrap=True, hexpand=True, css_classes=["lichat-status-caption"]))
                return
            try:
                self.draw(content)
            except GLib.Error:
                self.put(Gtk.Label(label="Dieser Status lässt sich nicht anzeigen", wrap=True, hexpand=True, css_classes=["lichat-status-caption"]))
                return
            self.passed = 0.0
            self.timer = GLib.timeout_add(TICK_MS, self.tick)
            if name != account.username:
                self.win.worker.do(lambda: account.seen_status(name, id_), lambda *_: self.win.fill_status_row())
                self.win.worker.wait(lambda: account.load_next_status(name, id_))
        self.win.worker.wait(lambda: account.open_status(name, id_), loaded)

    def put(self, widget):
        while (child := self.stage.get_first_child()) is not None:
            self.stage.remove(child)
        self.stage.append(widget)

    def draw(self, content):
        text = content["text"]
        told = content["beschreibung"]             # what is written on the picture (048a8652)
        self.lasts = SHOWN_S + min(len(text) + len(told), 2 * TEXT_MAX) / 25
        if content["art"] is None:
            label = Gtk.Label(label=text, wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR, justify=Gtk.Justification.CENTER, hexpand=True, margin_start=60, margin_end=60,
                              css_classes=["lichat-status-text"] + (["lichat-status-text-long"] if len(text) > 200 else []))
            ground = Gtk.Box(hexpand=True, css_classes=[style_of(content["stil"])])
            ground.append(label)
            self.put(ground)
            return
        if content["art"] == "bild":
            paint = textur.texture(content["daten"], textur.WHOLE)
        else:
            self.file = self.win.private_folder() / f"status-{secrets.token_hex(8)}.mp4"          # in memory only; gone with the next one
            fd = os.open(self.file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "wb") as f:
                f.write(content["daten"])
            paint = None
            self.lasts = content["dauer"] or CLIP_S
        picture = Gtk.Picture.new_for_paintable(paint)
        if paint is None:
            self.media = Player(self.file, picture.set_paintable, on_refused=lambda words: self.put(
                Gtk.Label(label=words, wrap=True, hexpand=True, css_classes=["lichat-status-caption"])))
            self.media.set_playing(not self.held)
        picture.set_content_fit(Gtk.ContentFit.CONTAIN)
        picture.set_hexpand(True)
        picture.set_alternative_text(told or f"{'Foto' if content['art'] == 'bild' else 'Clip'} von {self.account.display(self.name)}")
        self.put(picture)
        self.caption.set_label(text)
        self.caption.set_visible(bool(text))

    # going on

    def hold(self, why, on):
        (self.held.add if on else self.held.discard)(why)
        self.pause.set_icon_name("media-playback-start-symbolic" if self.held else "media-playback-pause-symbolic")
        self.pause.set_tooltip_text("Fortsetzen" if self.held else "Anhalten")
        if self.media is not None and self.media.get_playing() == bool(self.held):
            self.media.set_playing(not self.held)

    def tick(self):
        if not any(s["id"] == self.id for s in self.listed()):           # deleted or over meanwhile
            self.timer = 0
            self.show(self.at)
            return False
        if self.held:
            return True
        self.passed += TICK_MS / 1000
        if self.media is not None and self.media.get_error() is None and self.media.is_prepared():
            self.passed = max(self.media.get_timestamp() / 1e6, 0) if not self.media.get_ended() else self.lasts
        bar = self.bars.get_first_child()
        for _ in range(self.at):
            bar = bar.get_next_sibling()
        bar.set_fraction(min(self.passed / self.lasts, 1))
        if self.passed >= self.lasts:
            self.timer = 0
            self.go(1, by_itself=True)
            return False
        return True

    def go(self, step, by_itself=False):
        if step > 0 and self.at + 1 < len(self.listed()) or step < 0 and self.at > 0:
            self.show(self.at + step)
            return
        people = self.account.status_people_with()
        if by_itself or self.name not in people:
            if step > 0:
                self.dialog.close()
            else:
                self.show(self.at)
            return
        order = [n for n in self.order if n in people]
        at = (order.index(self.name) if self.name in order else 0) + step
        if 0 <= at < len(order):
            self.person(order[at], last=step < 0)
        elif step > 0:
            self.dialog.close()
        else:
            self.show(self.at)

    def key(self, _keys, key, *_):
        writing = self.answer.get_focus_child() is not None
        if writing and self.answer.get_text() or writing and key == Gdk.KEY_space:
            return False
        if key in (Gdk.KEY_Left, Gdk.KEY_Right):
            self.go(1 if key == Gdk.KEY_Right else -1)
            return True
        if key == Gdk.KEY_space:
            self.hold("taste", "taste" not in self.held)
            return True
        return False

    # doing

    def reply(self):
        text, name, id_ = self.answer.get_text().strip(), self.name, self.id
        if not text:
            return
        self.answer.set_sensitive(False)

        def done(_r, error):
            if self.win.status_viewer is not self:
                self.win.show_notice(error)
                return
            self.answer.set_sensitive(True)
            if error:
                self.answer.set_tooltip_text(str(error))
                self.caption.set_label(str(error))
                self.caption.set_visible(True)
                return
            self.answer.set_text("")
            self.answer.set_placeholder_text("Gesendet")
            self.view.grab_focus()
            self.win.fill_list()
            self.win.show_conversation()
        self.win.worker.do(lambda: self.account.answer_status(name, id_, text), done)

    def show_viewers(self):
        """Mine: who has seen it, who could not get it, who is meant."""
        account, status = self.account, next((s for s in self.account.my_statuses() if s["id"] == self.id), None)
        if status is None:
            return
        self.hold("liste", True)
        seen = [f"{account.display(n)}, {time.strftime('%H:%M', time.localtime(at))}" for n, at in sorted(status["gesehen"].items(), key=lambda e: e[1])]
        rest = [account.display(n) for n in status["an"] if n not in status["gesehen"] and n not in status["nicht"]]
        dialog = Adw.AlertDialog(heading="Dein Status")
        if not account.read_receipts:
            dialog.set_body("Deine Lesebestätigungen sind aus. Deshalb zeigt LiChat nicht, wer ihn gesehen hat.")
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        for heading, lines in (("Gesehen", seen if account.read_receipts else []), ("Kann ihn sehen", rest), ("Nicht zugestellt", [account.display(n) for n in status["nicht"]])):
            if lines:
                box.append(Gtk.Label(label=heading, xalign=0, css_classes=["lichat-name"], margin_top=6))
                for line in lines:
                    box.append(Gtk.Label(label=line, xalign=0, wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR))
        dialog.set_extra_child(Gtk.ScrolledWindow(child=box, max_content_height=320, propagate_natural_height=True, hscrollbar_policy=Gtk.PolicyType.NEVER))
        dialog.add_response("fertig", "Fertig")
        dialog.connect("response", lambda *_: self.hold("liste", False))
        dialog.present(self.dialog)
        self.viewers = dialog

    def ask_delete(self):
        """The bin lies where one also clicks to go on (Michelle 27.12.): not at the first click."""
        id_ = self.id
        self.hold("löschen", True)
        ask = Adw.AlertDialog(heading="Status löschen?", body="Er verschwindet bei allen, die ihn sehen können.")
        ask.add_response("abbrechen", "Abbrechen")
        ask.add_response("loeschen", "Status löschen")
        ask.set_response_appearance("loeschen", Adw.ResponseAppearance.DESTRUCTIVE)
        ask.set_close_response("abbrechen")
        ask.set_default_response("abbrechen")          # Enter never removes anything

        def answered(_ask, response):
            self.hold("löschen", False)
            if response == "loeschen" and self.id == id_ and self.win.status_viewer is self:
                self.delete()
        ask.connect("response", answered)
        ask.present(self.dialog)
        self.asking = ask

    def delete(self):
        id_ = self.id
        self.stop()

        def done(_r, error):
            if self.win.status_viewer is self:
                self.show(self.at)
            left = self.account.status_deleting
            self.win.show_notice(error or ("Der Status ist hier gelöscht. Beim Server geht es weiter, sobald er erreichbar ist." if left else None))
            self.win.fill_list()
        self.win.worker.do(lambda: self.account.delete_status([id_]), done)

    # over

    def stop(self):
        if self.timer:
            GLib.source_remove(self.timer)
            self.timer = 0
        if self.media is not None:
            self.media.close()
            self.media = None
        if self.file is not None:
            self.file.unlink(missing_ok=True)
            self.file = None

    def closed(self, *_):
        self.turn += 1
        self.stop()
        self.win.status_viewer = None
        self.win.fill_list()


# as in style.css, from corner to corner; the same on Android (StatusView.kt, GROUNDS)
PAPERS = {"blau": ((29, 99, 216), (18, 53, 127)), "gruen": ((31, 122, 69), (13, 69, 39)), "orange": ((184, 80, 11), (122, 44, 6)),
          "rosa": ((184, 48, 111), (112, 26, 71)), "lila": ((106, 63, 196), (58, 32, 128)), "grau": ((74, 77, 87), (38, 40, 46))}


def children(box):
    child = box.get_first_child()
    while child is not None:
        yield child
        child = child.get_next_sibling()


class StatusMaker:
    """Text on a colour, plain or with everything that goes on a photo (048a8652), or a photo or clip with a text to it; who sees it stands beside „Teilen“."""

    def __init__(self, win):
        self.win, self.account, self.style = win, win.account, "blau"
        self.data = self.kind = self.seconds = self.media = self.file = None
        self.plain = self.drawing = None           # the photo or clip without anything on it, and what is on it: it can be changed until it is shared
        self.board = None                          # words that are more than plain: the area with everything on it
        self.stopped, self.share_after, win.status_maker, self.working, self.leaving = False, False, self, False, None
        self.dialog = Adw.Dialog(title="Neuer Status", content_width=440, content_height=620)
        self.dialog.connect("closed", self.closed)
        self.dialog.connect("close-attempt", lambda *_: self.ask_leave())
        page = Adw.ToolbarView()
        page.add_top_bar(Adw.HeaderBar())
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, margin_start=16, margin_end=16, margin_bottom=16)
        self.stage = Gtk.Overlay(vexpand=True, css_classes=["lichat-status-card", style_of("blau")], overflow=Gtk.Overflow.HIDDEN)
        self.preview = Gtk.Picture(content_fit=Gtk.ContentFit.CONTAIN, visible=False)
        self.words = Gtk.Label(wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR, justify=Gtk.Justification.CENTER, css_classes=["lichat-status-text"], margin_start=20, margin_end=20,
                               ellipsize=Pango.EllipsizeMode.END, lines=14)
        self.stage.set_child(self.preview)
        self.stage.add_overlay(self.words)
        box.append(self.stage)
        self.colours = Gtk.Box(spacing=8, halign=Gtk.Align.CENTER)
        first = None
        for key, label in STYLES:
            dot = Gtk.ToggleButton(css_classes=["lichat-status-dot", style_of(key)], group=first, active=key == "blau", tooltip_text=label)
            dot.update_property([Gtk.AccessibleProperty.LABEL], [label])
            dot.connect("toggled", lambda b, k=key: b.get_active() and self.colour(k))
            first = first or dot
            self.colours.append(dot)
        box.append(self.colours)
        self.text = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR, top_margin=8, bottom_margin=8, left_margin=10, right_margin=10,
                                 input_hints=Gtk.InputHints.UPPERCASE_SENTENCES | Gtk.InputHints.SPELLCHECK | Gtk.InputHints.EMOJI)
        self.text.update_property([Gtk.AccessibleProperty.LABEL], ["Text für den Status"])
        self.text.get_buffer().connect("changed", self.typed)
        self.field = Gtk.ScrolledWindow(child=self.text, min_content_height=64, max_content_height=100, css_classes=["card"], hscrollbar_policy=Gtk.PolicyType.NEVER)
        box.append(self.field)
        line = Gtk.Box(spacing=8)
        self.camera = Gtk.Button(label="Kamera", css_classes=["flat"])
        self.camera.connect("clicked", lambda *_: self.film())
        line.append(self.camera)
        self.pick = Gtk.Button(label="Foto oder Clip …", css_classes=["flat"])
        self.pick.connect("clicked", lambda *_: self.choose())
        line.append(self.pick)
        self.mark = Gtk.Button(label="Text und mehr …", css_classes=["flat"])
        self.mark.connect("clicked", lambda *_: self.draw_on())
        line.append(self.mark)
        self.drop = Gtk.Button(label="Entfernen", css_classes=["flat", "lichat-remove"], visible=False)
        self.drop.connect("clicked", lambda *_: self.fresh(None, None) if self.board is None else self.words_again(self.board.said))
        line.append(self.drop)
        self.count = Gtk.Label(css_classes=["lichat-subtitle"], hexpand=True, xalign=1)
        line.append(self.count)
        box.append(line)
        self.note = Gtk.Label(wrap=True, xalign=0, css_classes=["lichat-subtitle"], label=HONEST)
        box.append(self.note)
        self.going = Gtk.ProgressBar(visible=False)
        box.append(self.going)
        line = Gtk.Box(spacing=8)
        self.who = Gtk.Button(css_classes=["flat"], hexpand=True, halign=Gtk.Align.START)
        self.who.connect("clicked", lambda *_: win.choose_audience(self.dialog, self.look))
        line.append(self.who)
        self.why = Gtk.Label(wrap=True, xalign=0, css_classes=["lichat-subtitle"], accessible_role=Gtk.AccessibleRole.STATUS)
        self.share = Gtk.Button(label="Teilen", css_classes=["suggested-action", "pill"])
        self.share.connect("clicked", lambda *_: self.publish())
        line.append(self.share)
        box.append(line)
        box.append(self.why)
        page.set_content(box)
        self.dialog.set_child(page)
        self.look()
        self.dialog.present(win)
        self.text.grab_focus()

    def written(self):
        buffer = self.text.get_buffer()
        return buffer.get_text(buffer.get_start_iter(), buffer.get_end_iter(), False).strip()

    def typed(self, *_):
        text = self.written()
        self.words.set_label(text)
        (self.words.add_css_class if len(text) > 200 else self.words.remove_css_class)("lichat-status-text-long")
        self.look()

    def look(self, *_):
        text = self.written()
        self.count.set_label(f"{len(text)} von {TEXT_MAX}" if len(text) > TEXT_MAX - 100 else "")
        self.who.set_label("Sehen können ihn: " + self.win.audience_text())
        self.who.get_child().set_ellipsize(Pango.EllipsizeMode.END)
        self.words.set_valign(Gtk.Align.END if self.data else Gtk.Align.CENTER)
        self.words.set_margin_bottom(12 if self.data else 0)
        self.colours.set_visible(not self.data or self.board is not None)
        self.field.set_visible(self.board is None)
        self.words.set_visible(self.board is None)
        self.drop.set_visible(bool(self.data))
        self.drop.set_label("Entfernen" if self.board is None else "Ohne Gestaltung")
        self.mark.set_tooltip_text("Texte, Emojis, Sticker und Zeichnungen auf das Foto oder den Clip setzen" if self.data and self.board is None
                                   else "Schrift, Größe, Farbe und Ausrichtung wählen, Emojis, Sticker und Zeichnungen dazusetzen")
        for widget in (self.camera, self.pick):          # something else: remove this first
            widget.set_visible(not self.data)
        (self.stage.add_css_class if self.data else self.stage.remove_css_class)("lichat-status-media")
        self.preview.set_visible(bool(self.data))
        why = "Bei dieser Auswahl sieht niemand deinen Status." if not self.account.status_audience() else f"Der Text ist zu lang, höchstens {TEXT_MAX} Zeichen." \
            if len(text) > TEXT_MAX else "Schreib zuerst etwas oder wähl ein Foto." if not text and not self.data else None
        self.why.set_label(why or "")
        self.why.set_visible(bool(why) and not self.working)
        self.share.set_sensitive(why is None and not self.working)
        self.dialog.set_can_close(not text and not self.data)

    def colour(self, key):
        self.stage.remove_css_class(style_of(self.style))
        self.style = key
        self.stage.add_css_class(style_of(key))
        if self.board is not None:                  # another area under the same words
            drawing = self.board.copy()
            self.busy(True)
            self.win.worker.wait(lambda: (drawing.paper(bilder.board(*PAPERS[key])), self.finished(drawing.finish()))[1], lambda made, error: self.designed(drawing, made, error))

    def ask_leave(self):
        """Something is written or chosen: it goes only after a yes."""
        if self.leaving is not None:
            return
        self.leaving = Adw.AlertDialog(heading="Status verwerfen?", body="Was du geschrieben oder gestaltet hast, geht verloren.")
        self.leaving.add_response("weiter", "Weiter bearbeiten")
        self.leaving.add_response("weg", "Verwerfen")
        self.leaving.set_response_appearance("weg", Adw.ResponseAppearance.DESTRUCTIVE)
        self.leaving.set_default_response("weiter")
        self.leaving.set_close_response("weiter")

        def answered(_d, answer):
            self.leaving = None
            if answer == "weg":
                self.dialog.force_close()
        self.leaving.connect("response", answered)
        self.leaving.present(self.dialog)

    def say(self, text):
        self.note.set_label(text or HONEST)
        self.win.offer(text)
        if text:
            self.note.announce(text, Gtk.AccessibleAnnouncementPriority.MEDIUM)

    def choose(self):
        dialog = Gtk.FileDialog(title="Foto oder Clip wählen")
        only = Gtk.FileFilter(name="Fotos und Videos")
        only.add_mime_type("image/*")
        only.add_mime_type("video/*")
        filters = Gio.ListStore.new(Gtk.FileFilter)
        filters.append(only)
        dialog.set_filters(filters)

        def chosen(d, result):
            try:
                self.load(Path(d.open_finish(result).get_path()))
            except GLib.Error:
                pass
        dialog.open(self.win, None, chosen)

    def film(self):
        from .status_kamera import StatusCamera
        if self.win.status_camera is None and not self.win.phone_holds_camera():
            StatusCamera(self.win, self.dialog, self.taken)

    def taken(self, photo, film):
        if self.stopped:
            if film is not None:
                film.unlink(missing_ok=True)
        else:
            self.load(film, photo, recorded=film is not None)

    def load(self, path, photo=None, recorded=False):
        """[path]: a file somebody chose, or what the camera [recorded] (it goes afterwards); [photo]: the bytes of a photo just taken."""
        clip = photo is None and (mimetypes.guess_type(path.name)[0] or "").startswith("video/")
        self.busy(True)
        self.say("Der Clip wird vorbereitet …" if clip else None)

        def job():
            if clip:
                try:
                    return prepare_clip(path)
                finally:
                    if recorded:
                        path.unlink(missing_ok=True)
            try:
                return self.account.prepare_photo(photo or path.read_bytes())[0], None, False
            except OSError:                       # also: no picture at all
                raise LiChatError("Dieses Foto lässt sich nicht lesen") from None

        def done(made, error):
            if self.stopped:
                return
            self.busy(False)
            self.say(str(error) if error else f"Der Clip ist auf die ersten {CLIP_S} Sekunden gekürzt." if made[2] else None)
            if made:
                self.fresh(made[0], "clip" if clip else "bild", made[1])
        self.win.worker.wait(job, done)

    def fresh(self, data, kind, seconds=None):
        self.plain, self.drawing, self.board = data, None, None
        self.take(data, kind, seconds)

    def draw_on(self):
        """The editor of the photos. On a clip it shows the first picture, what is put there stands on all of them. Without either: an area for words."""
        if not self.data or self.board is not None:
            self.design()
            return
        clip, plain, was, file = self.kind == "clip", self.plain, self.drawing, self.file
        self.busy(True)

        def opened(drawing, error):
            if self.stopped:
                return
            self.busy(False)
            if drawing is None:
                self.say(str(error))
                return
            self.markup = MarkupWindow(self.win, drawing, lambda made: self.drawn(plain, drawing, made), make, film=clip, words=16)          # a status is seen for a few seconds: large
            self.markup.present()

        def make(made):
            if not clip:
                return self.account.prepare_photo(made)[0], None
            if not drawing_of[0].marks:
                return plain, self.seconds
            return self.with_marks(plain, made)
        drawing_of = []

        def job():
            drawing_of.append(was.copy() if was is not None else bilder.Drawing.of(first_picture(file) if clip else plain))
            return drawing_of[0]
        self.win.worker.wait(job, opened)

    def design(self):
        text, paper, was = self.written(), PAPERS[self.style], self.board
        self.busy(True)

        def opened(drawing, error):
            if self.stopped:
                return
            self.busy(False)
            if drawing is None:
                self.say(str(error))
                return
            self.markup = MarkupWindow(self.win, drawing, lambda made: self.designed(drawing, made), self.finished)
            self.markup.present()
        self.win.worker.wait(lambda: was.copy() if was is not None else bilder.Drawing.written(bilder.board(*paper), text), opened)

    def finished(self, made):
        return self.account.prepare_photo(made)[0]

    def designed(self, drawing, made, error=None):
        if self.stopped:
            return
        self.busy(False)
        if made is None:
            self.say(str(error))
        elif drawing.plain is not None:             # nothing was done to them: they stay words
            self.words_again(drawing.plain)
        else:
            self.board = drawing
            self.take(made, "bild")

    def words_again(self, text):
        self.fresh(None, None)
        self.text.get_buffer().set_text(text)

    def with_marks(self, clip, marks):
        fd, name = klartext.file(".mp4", len(clip))
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(clip)
            return prepare_clip(name, marks)[:2]
        finally:
            os.unlink(name)

    def drawn(self, plain, drawing, made):
        if not self.stopped and self.plain is plain:
            self.drawing = drawing
            self.take(made[0], self.kind, made[1])

    def take(self, data, kind, seconds=None):
        self.quiet()
        self.data, self.kind, self.seconds = data, kind, seconds
        if kind == "bild":
            self.preview.set_paintable(Gdk.Texture.new_from_bytes(GLib.Bytes.new(data)))
        elif kind == "clip":
            self.file = self.win.private_folder() / f"status-{secrets.token_hex(8)}.mp4"
            fd = os.open(self.file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "wb") as f:
                f.write(data)
            self.preview.set_paintable(None)
            self.media = Player(self.file, self.preview.set_paintable, sound=False, loop=True, on_refused=self.say)
            self.media.play()
        else:
            self.preview.set_paintable(None)
        self.look()

    def busy(self, on):
        self.working = on
        for widget in (self.camera, self.pick, self.mark, self.text, self.who, self.drop, self.colours):
            widget.set_sensitive(not on)
        if on:
            self.share.set_sensitive(False)
        else:
            self.look()

    def publish(self):
        if self.account.status_choice is None:            # the first time: decide who sees it
            def chosen():
                if self.account.status_choice is not None and not self.stopped:
                    self.look()
                    if self.share.get_sensitive():
                        self.publish()
            self.win.choose_audience(self.dialog, chosen)
            return
        account, text, style, data, kind, seconds, told = self.account, self.written(), self.style, self.data, self.kind, self.seconds, ""
        if self.board is not None:
            text, told = "", self.board.said           # it stands on the picture already
        self.busy(True)
        self.say(None)
        self.going.set_visible(True)

        def moved(sent, total):
            GLib.idle_add(self.going.set_fraction, sent / total)

        def done(_id, error):
            if self.stopped:
                self.win.fill_list()
                return
            self.going.set_visible(False)
            self.busy(False)
            if error:
                self.say(str(error))
                return
            self.dialog.force_close()
        self.win.uploader.do(lambda: account.publish_status(text, style, data, kind, seconds, progress=moved, cancelled=lambda: self.stopped, description=told), done)

    def quiet(self):
        if self.media is not None:
            self.media.close()
            self.media = None
        if self.file is not None:
            self.file.unlink(missing_ok=True)
            self.file = None

    def closed(self, *_):
        self.stopped = True
        self.quiet()
        self.win.status_maker = None
        self.win.fill_list()
