"""One's own Mastodon account in the window (3f187e40): signing in later on, its settings, and what differs from the bridge (fedi_view.py) – answers,
edits, groups. The words are those of docs/MASTODON-SCHNITTSTELLE.md."""

import re
import threading
from collections import OrderedDict
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, GLib, Gtk, Pango  # noqa: E402

from .konten import Together, is_masto, together  # noqa: E402
from .masto import SAID, Masto  # noqa: E402
from .photo_view import free_name, in_size, is_photo, texture_of  # noqa: E402

BLOCKING = "Das gilt in deinem ganzen Mastodon-Account, nicht nur in LiChat."
ONLY_SENT = "Mastodon meldet nicht, ob eine Nachricht angekommen ist oder gelesen wurde. Deshalb steht hier nur „Gesendet“."
KEPT_BACK = "Dein Server hat eine Nachricht nicht als private angenommen. LiChat sendet deshalb nichts mehr über ihn. Unter „Mastodon-Account …“ kannst du das ändern."
NOT_ALONE = ("win.koppler", "win.rundruf", "win.funkgeraet", "win.name", "win.geraete", "win.sicherung", "win.speicher", "win.bild", "win.lesebestaetigungen", "win.tippanzeige", "win.fotos_hoch", "win.linkvorschau", "win.kontoloeschen")


class MastoListener:
    """Keeps up with Mastodon beside LiChat's own connection. Also stands in for it (app.Listener) where there is no LiChat account."""

    def __init__(self, masto, on_news, seen):
        self.masto, self.running = masto, True
        masto.on_change, masto.in_front = lambda news: GLib.idle_add(on_news, news), seen
        threading.Thread(target=masto.listen, args=(lambda: not self.running,), daemon=True).start()

    def soon(self):
        self.masto.soon()

    def look_after(self):
        pass

    def end(self):
        self.running = False
        threading.Thread(target=self.masto.stop, daemon=True).start()


class MastoUI:
    """Mixed into app.Window."""

    masto_listener = None
    masto_dialog = None

    def with_masto(self, lichat):
        """The LiChat account (or None) with the Mastodon account of this device, if there is one."""
        return together(lichat, next(iter(Masto.all(self.folder, self.key_store)), None), self.folder)

    @property
    def masto(self):
        return self.account.masto if isinstance(self.account, Together) else None

    @property
    def alone(self):
        return isinstance(self.account, Together) and self.account.alone

    def masto_setup(self):
        """From show_main, when the menu stands."""
        menu = self.main_menu
        for name, job in (("mastodon", self.show_masto), ("einladung", self.invited_later)):
            action = Gio.SimpleAction.new(name, None)
            action.connect("activate", lambda *_, j=job: j())
            self.add_action(action)
        if self.alone:
            for at in reversed(range(menu.get_n_items())):
                action = menu.get_item_attribute_value(at, "action", None)
                if action and action.get_string() in NOT_ALONE:
                    menu.remove(at)
        at = next(i for i in range(menu.get_n_items()) if (a := menu.get_item_attribute_value(i, "action", None)) and a.get_string() == "win.ueber")
        menu.insert(at, "Mastodon-Account …" if self.masto else "Mastodon-Account hinzufügen …", "win.mastodon")
        if self.alone:
            menu.insert(at + 1, "Ich habe eine LiChat-Einladung …", "win.einladung")
        if self.masto_listener:
            self.masto_listener.end()
            self.masto_listener = None
            GLib.source_remove(self.masto_looks)
        if self.masto:
            self.masto_looks = GLib.timeout_add_seconds(self.LOOK_S, self.masto_look)
            self.masto_listener = MastoListener(self.masto, self.masto_news, lambda: self.in_sight)

    def masto_news(self, news):
        if self.masto and self.masto.signed_out:
            self.fill_list()
            self.show_conversation()
        self.tell(news)

    def again_main(self, lichat):
        """Another set of accounts: the window is built anew."""
        self.stop()
        self.current, self.composing, self.shown, self._draft_cid = None, False, None, None
        self.account = self.with_masto(lichat)
        self.requests_in_menu = False
        self.show_main() if self.account is not None else self.show_setup()

    def only_lichat(self):
        account = self.account
        return account if not isinstance(account, Together) else None if account.alone else account.lichat

    def masto_signed_in(self, _masto):
        from .app import autostart
        if self.account is None and self.settings["hintergrund"] and not self.separate:
            autostart(True)
        self.again_main(self.only_lichat())

    def invited_later(self):
        """Mastodon was first, an invitation came later."""
        self.show_invitation()

    # ------------------------------------------------------------------------------------------ the account

    def sign_in_masto(self, typed=""):
        from .start_view import MastoSignIn
        dialog = Adw.Dialog(title="Dein Mastodon-Account", content_width=560, content_height=560)
        page = MastoSignIn(self.folder, self.key_store, lambda masto: (dialog.force_close(), self.masto_signed_in(masto)), typed)
        page.set_margin_start(20)
        page.set_margin_end(20)
        page.set_margin_bottom(20)
        page.add_css_class("lichat-start")
        page.set_valign(Gtk.Align.CENTER)
        view = Adw.ToolbarView(content=Gtk.ScrolledWindow(child=page, hscrollbar_policy=Gtk.PolicyType.NEVER))
        view.add_top_bar(Adw.HeaderBar())
        dialog.set_child(view)
        dialog.connect("closed", lambda *_: page.close())
        dialog.page = page
        self.masto_dialog = dialog
        dialog.present(self)
        page.address.grab_focus()

    def show_masto(self):
        masto = self.masto
        if masto is None:
            self.sign_in_masto()
            return
        from .fedi_view import OPEN_LINE, small
        dialog = Adw.AlertDialog(heading="Mastodon-Account", body="Dieses Gerät ist abgemeldet. Deine Gespräche bleiben lesbar." if masto.signed_out else "")
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        box.append(Gtk.Label(label=masto.me, selectable=True, wrap=True, wrap_mode=Pango.WrapMode.CHAR, css_classes=["lichat-name"]))
        box.append(Gtk.Label(label=OPEN_LINE, css_classes=["lichat-fedi-open"]))

        def way(label, job, css="lichat-choice"):
            button = Gtk.Button(label=label, css_classes=["flat", css], halign=Gtk.Align.START)
            button.connect("clicked", lambda *_: job())
            box.append(button)
        if masto.signed_out:
            way("Neu anmelden …", lambda: (dialog.force_close(), self.sign_in_masto(masto.me)))
        if masto.not_private:
            box.append(small(SAID["nicht_privat"]))
            way("Wieder über diesen Server senden", lambda: (dialog.force_close(), self.worker.do(masto.trust_again, lambda *_: self.show_conversation())))
        for address in masto.blocked:
            line = Gtk.Box(spacing=8)
            line.append(small(f"Blockiert: {address}", hexpand=True))
            free = Gtk.Button(label="Zulassen", css_classes=["flat"], valign=Gtk.Align.CENTER)
            free.connect("clicked", lambda _b, a=address, li=line: self.worker.do(lambda: masto.block(a, False), lambda _r, error: (
                self.show_notice(error), li.set_visible(bool(error)), self.show_conversation())))
            line.append(free)
            box.append(line)
        way("Abmelden …", lambda: (dialog.force_close(), self.ask_masto_leave()), "lichat-remove")
        dialog.set_extra_child(box)
        dialog.add_response("fertig", "Fertig")
        self.masto_dialog = dialog
        dialog.present(self)

    def ask_masto_leave(self, only_here=False, said=None):
        masto = self.masto
        dialog = Adw.AlertDialog(heading="Von Mastodon abmelden?" if not said else "Noch nicht abgemeldet",
                                 body=said or f"LiChat entfernt die Gespräche von {masto.me} von diesem Gerät. Bei deinem Anbieter bleiben sie bestehen.")
        dialog.add_response("nein", "Später noch einmal" if said else "Abbrechen")
        dialog.add_response("ja", "Nur hier abmelden" if said else "Abmelden")
        dialog.set_response_appearance("ja", Adw.ResponseAppearance.DESTRUCTIVE)
        dialog.set_close_response("nein")
        dialog.set_default_response("nein")          # Enter never removes anything

        def left(_r, error):
            if error:
                self.ask_masto_leave(True, error)
            else:
                self.again_main(self.only_lichat())
        dialog.connect("response", lambda _d, answer: answer == "ja" and self.worker.do(lambda: masto.leave(only_here), left))
        self.masto_dialog = dialog
        dialog.present(self)

    # ------------------------------------------------------------------------------------------ a conversation

    def masto_open(self, cid):
        """Opened: the history comes in the background, what is there shows at once."""
        from .app import Worker
        masto = self.masto

        def loaded(changed, error):
            if changed and self.current == cid and masto is self.masto:
                self.fill_list()
                self.show_conversation()
        if masto and not masto.signed_out:
            Worker.wait(lambda: masto.load(cid), loaded)

    LOOK_S = 60
    masto_looking = False

    def masto_look(self):
        """Every minute, only while the conversation is really looked at: what the other side took back or changed (Michelle 28.12.)."""
        from .app import Worker
        masto, cid = self.masto, self.current
        if self.masto_looking or not self.masto_photos() or masto is None or masto.signed_out or not (self.is_active() and self.get_visible()):
            return True

        def looked(changed, error):
            self.masto_looking = False
            if changed and self.current == cid and masto is self.masto:
                self.fill_list()
                self.show_conversation()
        self.masto_looking = True
        Worker.wait(lambda: masto.look_over(cid), looked)
        return True

    def masto_note(self, cid):
        """Why nothing can be written here, or None."""
        masto = self.masto
        if masto.can_write(cid):
            return None
        return ("Dieses Gerät ist bei deinem Mastodon-Anbieter abgemeldet. Unter „Mastodon-Account …“ meldest du dich neu an." if masto.signed_out
                else KEPT_BACK if masto.not_private else "Du hast eine Person in diesem Gespräch blockiert.")

    def masto_send(self, plain=False):
        """Into the conversation on the screen: a new message, an answer, or an edit. [plain]: other people's @ are taken away."""
        masto, cid, text = self.masto, self.current, self.input.get_text().strip()
        photos = self.staged if self.editing is None else []
        if not text and not photos and not (self.editing or {}).get("anhaenge"):
            return
        editing, reply = self.editing, (self.reply_to or {}).get("mid")
        foreign = masto.strangers(cid, text)
        if foreign and not plain:
            self.ask_masto_at(foreign)
            return
        if foreign:
            for name in sorted(foreign, key=len, reverse=True):
                text = re.sub(r"(?<![=/\w])" + re.escape(name) + r"(?![\w@])", name[1:].replace("@", " bei "), text, flags=re.I)
        self.input.set_text("")
        self.end_reply()
        if photos:
            self.set_staged([])
        self.input.grab_focus()

        def done(_message, error):
            if error and photos and not any(a.get("lokal") for m in masto.chats.get(cid, {}).get("messages", [])[-3:] for a in m.get("anhaenge") or []):
                self.staged_keeper.do(lambda: masto.set_draft_photos(cid, [p.kept() for p in photos]))      # nothing of it stands in the conversation
                if self.staged_for == cid and not self.staged:
                    self.set_staged(photos)
            kept = editing is None and any(m.get("text") == text for m in masto.chats.get(cid, {}).get("messages", [])[-3:])
            if error and not kept and self.current == cid and not self.input.get_text():
                self.input.set_text(text)             # too long, no connection for an edit …: nothing typed is lost
                if editing is not None:
                    self.editing = editing
                    self.reply_label.set_label(f"Nachricht bearbeiten: {editing.get('text', '')}")
                    self.reply_line.set_visible(True)
            self.show_notice(None if error == SAID["nicht_privat"] else error)      # under the message and in place of the input already
            self.fill_list()
            self.show_conversation()
        if photos:
            self.uploader.do(lambda: masto.send(cid, text, reply, changed=self.upload_moved, pictures=[(p.data, p.alt) for p in photos]), done)
        else:
            self.worker.do((lambda: masto.edit(cid, editing["mid"], text)) if editing is not None else lambda: masto.send(cid, text, reply, changed=self.upload_moved), done)

    def ask_masto_at(self, foreign):
        dialog = Adw.AlertDialog(heading="Nicht gesendet", body=f"Mit „{foreign[0]}“ ginge die Nachricht auch an diese Person. Nimm das @ weg.")
        dialog.add_response("nein", "Ändern")
        dialog.add_response("ja", "Ohne @ senden")
        dialog.set_response_appearance("ja", Adw.ResponseAppearance.SUGGESTED)
        dialog.set_close_response("nein")
        dialog.connect("response", lambda _d, answer: self.masto_send(plain=True) if answer == "ja" else self.input.grab_focus())
        self.masto_dialog = dialog
        dialog.present(self)

    def masto_failed(self, cid, message):
        """„Nicht gesendet“ with the reason; a click sends it again, and asks first when it could arrive twice."""
        masto, why = self.masto, message.get("gescheitert")
        text = "Vielleicht war sie öffentlich zu sehen. LiChat hat sie gelöscht." if why == "nicht_privat" else f"Nicht gesendet: {SAID.get(why, SAID['abgelehnt'])}\nErneut senden" if why \
            else "Nicht gesendet – klicken zum Wiederholen"
        label = Gtk.Label(label=text, wrap=True, justify=Gtk.Justification.RIGHT, xalign=1, max_width_chars=44)
        retry = Gtk.Button(child=label, css_classes=["flat", "lichat-failed"], halign=Gtk.Align.END, can_target=masto.can_write(cid), focusable=masto.can_write(cid))

        def go():
            self.worker.do(lambda: masto.retry(cid, message["mid"], changed=self.upload_moved),
                           lambda _r, error: (self.show_notice(error), self.fill_list(), self.show_conversation()))

        def clicked(*_):
            if masto.maybe_twice(message):
                self.masto_ask("Noch einmal senden?", "Vielleicht ist die Nachricht schon angekommen. Dann steht sie dort zweimal.", "Noch einmal senden", go)
            else:
                go()
        retry.connect("clicked", clicked)
        return retry

    def masto_ask(self, heading, body, yes, job, red=False):
        dialog = Adw.AlertDialog(heading=heading, body=body)
        dialog.add_response("nein", "Abbrechen")
        dialog.add_response("ja", yes)
        dialog.set_response_appearance("ja", Adw.ResponseAppearance.DESTRUCTIVE if red else Adw.ResponseAppearance.SUGGESTED)
        dialog.set_close_response("nein")
        dialog.set_default_response("nein" if red else "ja")          # Enter never removes anything
        dialog.connect("response", lambda _d, answer: answer == "ja" and job())
        self.masto_dialog = dialog
        dialog.present(self)

    def masto_entries(self, cid, message):
        """For the menu of a message: [(label, job, red)]"""
        masto, mid = self.masto, message["mid"]
        mine, out = masto.can_change(message), bool(message.get("masto_id"))
        entries = []
        if message.get("zurueckgerufen"):
            return entries
        if out and masto.can_write(cid):
            entries.append(("Antworten", lambda: self.start_reply(message), False))
        if message.get("text"):
            entries.append(("Kopieren", lambda: self.get_clipboard().set(message["text"]), False))
        if masto.can_edit(message) and masto.can_write(cid):
            entries.append(("Bearbeiten", lambda: self.start_edit(message), False))
        page = masto.link(cid, mid)
        if page:
            entries.append(("Im Browser öffnen …", lambda: self.ask_fedi_link({"url": page}), False))
        if mine:
            entries.append(("Info", lambda: self.masto_info(message), False))
            entries.append(("Nachricht zurückziehen …", lambda: self.masto_ask(
                "Nachricht zurückziehen?", "Dein Mastodon-Server löscht sie sofort. Das lässt sich nicht rückgängig machen. Andere Server können sie trotzdem behalten.", "Zurückziehen", lambda: self.unsend(cid, mid), True), True))
        entries.append(("Nur hier löschen", lambda: self.worker.do(lambda: masto.delete_message(cid, mid), lambda *_: (self.fill_list(), self.show_conversation())), True))
        return entries

    def masto_info(self, message):
        import time
        dialog = Adw.AlertDialog(heading="Info", body=f"Gesendet: {time.strftime('%d.%m.%Y, %H:%M', time.localtime(message['at']))}\n\n{ONLY_SENT}")
        dialog.add_response("fertig", "Fertig")
        self.masto_dialog = dialog
        dialog.present(self)

    def masto_people(self, box, button, cid):
        """The lower part of a conversation's info: who is in it, muting, blocking."""
        masto = self.masto
        for person in masto.chats[cid]["teilnehmer"]:
            address = person["adresse"]
            blocked = address in masto.blocked
            block = Gtk.Button(label=f"{address} {'nicht mehr blockieren' if blocked else 'blockieren …'}", css_classes=["flat", "lichat-remove"], halign=Gtk.Align.START,
                               sensitive=not masto.signed_out)
            block.get_child().set_ellipsize(Pango.EllipsizeMode.MIDDLE)
            block.connect("clicked", lambda _b, a=address, on=not blocked: (button.popdown(), self.masto_block(a, on)))
            box.append(block)

    # ------------------------------------------------------------------------------------------ pictures

    PICTURE_W, PICTURE_H = 260, 320
    masto_loader = None

    def masto_photos(self):
        return not self.composing and is_masto(self.current)

    def masto_files(self, paths, cid):
        photos = [p for p in paths if is_photo(p)]
        if len(photos) < len(paths):
            self.show_notice("Über Mastodon sendet LiChat nur Fotos.")
        if photos:
            self.stage_paths(photos, cid=cid)

    def masto_picture(self, cid, message, index, side):
        """A picture in its bubble. Its place has its size from the start, so nothing jumps; what the sender marked as sensitive is loaded only
        after a click – on the content warning, where there is one: it is not asked twice (Michelle 28.12.)."""
        from .app import Worker
        masto, a = self.masto, message["anhaenge"][index]
        if self.masto_loader is None:
            self.masto_loader, self.masto_seen, self.masto_open_ones = Worker(), OrderedDict(), set()
        wide, high = a.get("breite") or 4, a.get("hoehe") or 3
        scale = min(self.PICTURE_W / wide, self.PICTURE_H / high)
        width, height = max(80, round(wide * scale)), max(60, round(high * scale))
        words = (a.get("alt") or "").strip()
        key = (cid, message["mid"], a.get("lokal") or a.get("vorschau_url"))
        place = Gtk.Button(css_classes=["flat", "lichat-masto-picture"], overflow=Gtk.Overflow.HIDDEN, halign=side, tooltip_text=words or None)

        def label(text):
            place.set_child(in_size(Gtk.Label(label=text, wrap=True, justify=Gtk.Justification.CENTER, margin_start=8, margin_end=8), width, height))

        def shown(texture):
            place.set_child(in_size(Gtk.Picture(paintable=texture, content_fit=Gtk.ContentFit.COVER, can_shrink=True), width, height))
            place.update_property([Gtk.AccessibleProperty.LABEL], [f"Foto: {words}" if words else "Foto ohne Beschreibung"])
            place.job = lambda: self.view_masto_picture(cid, message, index)

        def load():
            label("Lädt …")
            place.job = lambda: None

            def done(texture, error):
                if texture is None:
                    label(error if a.get("lokal") else f"{error}\nNoch einmal versuchen")
                    place.job = load
                    return
                self.masto_seen[key] = texture
                while len(self.masto_seen) > 60:
                    self.masto_seen.popitem(last=False)
                shown(texture)
            self.masto_loader.do(lambda: texture_of(masto.picture(cid, message["mid"], index)), done)

        def uncover():
            self.masto_open_ones.add(key)
            load()
        place.connect("clicked", lambda *_: place.job())
        if a.get("heikel") and not message.get("hinweis") and key not in self.masto_open_ones:
            label("Heikler Inhalt\nAnzeigen")
            place.update_property([Gtk.AccessibleProperty.LABEL], ["Foto mit heiklem Inhalt anzeigen"])
            place.job = uncover
        elif key in self.masto_seen:
            self.masto_seen.move_to_end(key)
            shown(self.masto_seen[key])
        else:
            load()
        return place

    def view_masto_picture(self, cid, message, index):
        """Large, with what the sender says about it, to be kept or opened in the browser."""
        from .app import Worker
        from .photo_view import ZoomPicture
        masto, a = self.masto, message["anhaenge"][index]
        view, note = ZoomPicture(lambda _step: None), Gtk.Label(label="Lädt …", wrap=True, margin_top=8, margin_bottom=8, margin_start=16, margin_end=16)
        view.set_focusable(True)
        bar = Adw.HeaderBar(title_widget=Adw.WindowTitle(title="Foto", subtitle=self.account.display(message["from"]) if message["from"] != self.account.username else "Du"),
                            css_classes=["lichat-viewer-bar"])
        window = Adw.Window(title="Foto", transient_for=self, destroy_with_parent=True, default_width=max(720, self.get_width()), default_height=max(560, self.get_height()),
                            css_classes=["lichat-viewer"])
        save = Gtk.Button(icon_name="document-save-symbolic", tooltip_text="Sichern …", sensitive=False)
        save.update_property([Gtk.AccessibleProperty.LABEL], ["Sichern …"])
        bar.pack_end(save)
        content = Adw.ToolbarView(content=view)
        content.add_top_bar(bar)
        content.add_bottom_bar(note)
        window.set_content(content)
        keys = Gtk.EventControllerKey()
        keys.connect("key-pressed", lambda _c, value, *_: value == Gdk.KEY_Escape and (window.close() or True))
        window.add_controller(keys)

        def keep(data):
            def chosen(dialog, result):
                try:
                    place = dialog.save_finish(result).get_path()
                    if place:
                        Path(place).write_bytes(data)
                except (GLib.Error, OSError):
                    return
            Gtk.FileDialog(title="Foto sichern", initial_name=free_name(GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_PICTURES) or "", "Foto.jpg")).save(window, None, chosen)

        def done(result, error):
            words = (a.get("alt") or "").strip()
            note.set_label(error or words)
            note.set_visible(bool(error or words))
            if result:
                view.set_paintable(result[1])
                view.update_property([Gtk.AccessibleProperty.LABEL], [f"Foto: {words}" if words else "Foto ohne Beschreibung"])
                save.set_sensitive(True)
                save.connect("clicked", lambda *_: keep(result[0]))

        def read():
            data = masto.picture(cid, message["mid"], index, whole=True)
            return data, texture_of(data)
        Worker.wait(read, done)
        self.masto_viewer = window
        window.present()

    def masto_block(self, address, on=True, then=None):
        masto = self.masto

        def done(_r, error):
            self.show_notice(error)
            self.fill_list()
            self.show_conversation()
            if then:
                then(None, error)

        def go():
            self.worker.do(lambda: masto.block(address, on), done)
        self.masto_ask(f"{address} blockieren?", BLOCKING, "Blockieren", go, True) if on else go()

    def masto_delete_chat(self, cid):
        masto = self.masto
        self.masto_ask("Gespräch löschen?", "LiChat blendet es auf diesem Gerät aus. Bei deinem Anbieter und bei den anderen bleibt es bestehen.", "Löschen",
                       lambda: self.worker.do(lambda: masto.delete_chat(cid), lambda *_: self.after_list_change(cid)), True)


__all__ = ["MastoUI", "is_masto"]
