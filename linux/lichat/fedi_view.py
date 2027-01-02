"""The Fediverse in the window (a18c028c, docs/FEDIVERSE-SCHNITTSTELLE.md, section 8). The rules are in fedi.py.

What must never be in doubt: which net a conversation belongs to. So it has its own colour, „Fediverse · unverschlüsselt“ stays under the
name, the input says „Fediverse-Nachricht“, and the net of a new conversation is chosen – an address never decides it."""

import time

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib, Gtk, Pango  # noqa: E402

from . import oeffnen  # noqa: E402
from .account import find_links  # noqa: E402
from .fedi import server_of, why  # noqa: E402
from .konten import is_masto  # noqa: E402
from .verlauf import snug  # noqa: E402

OPEN_LINE = "Fediverse · unverschlüsselt"
NOT_HERE = "Das geht im Fediverse nicht. Dort gibt es bei LiChat nur Text."
READ_BY = "Dein Server und der andere Server können diese Nachrichten lesen."
# Mastodon filters private mentions of people one does not follow: „Zugestellt“ is true, and still nobody may notice (same words on Android)
FEDI_FIRST = "Wer dir auf Mastodon nicht folgt, findet deine Nachricht dort oft nur unter „Gefilterte Benachrichtigungen“."
LINK_NAMES = {"bild": "Bild", "video": "Video", "ton": "Ton", "datei": "Datei", "umfrage": "Umfrage", "zitat": "Zitierten Beitrag"}


def small(text, *more, **how):
    return Gtk.Label(label=text, xalign=0, wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR, css_classes=["lichat-subtitle", *more], **how)


class FediUI:
    """Mixed into app.Window – uses its account, worker, input, show_notice, show_conversation, fill_list."""

    net = "lichat"                     # for the conversation being started
    fedi_dialog = None

    def fedi_setup(self):
        """From show_main: the choice above „An:“."""
        self.fedi_open = set()          # content warnings tapped open, until the conversation is left
        self.net_line = Gtk.Box(css_classes=["linked"], halign=Gtk.Align.CENTER, margin_top=8, visible=False)
        self.net_lichat = Gtk.ToggleButton(label="LiChat", active=True)
        self.net_fedi = Gtk.ToggleButton(label="Fediverse", group=self.net_lichat)
        self.net_lichat.update_property([Gtk.AccessibleProperty.LABEL], ["LiChat, verschlüsselt"])
        self.net_fedi.update_property([Gtk.AccessibleProperty.LABEL], ["Fediverse, unverschlüsselt"])
        self.net_fedi.connect("toggled", lambda b: self.choose_net("fediverse" if b.get_active() else "lichat"))
        self.net_line.append(self.net_lichat)
        self.net_line.append(self.net_fedi)
        self.pane.insert_child_after(self.net_line, self.pin_bar)
        self.fedi_words = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_start=24, margin_end=24, margin_top=16, visible=False)
        for text in (READ_BY, FEDI_FIRST):
            self.fedi_words.append(Gtk.Label(label=text, wrap=True, justify=Gtk.Justification.CENTER, css_classes=["lichat-subtitle"]))
        self.fedi_in_menu = False

    def choose_net(self, net):
        self.net = net
        self.show_conversation()

    def fedi_here(self):
        """Would what is typed now go into the Fediverse?"""
        return self.net == "fediverse" if self.composing else self.account is not None and self.current is not None and self.account.is_fedi(self.current)

    def show_net(self):
        """From show_conversation, before anything else: colour, input and tools of the net this belongs to."""
        choice = self.composing and self.partner is None and self.account.fedi_ready() and not self.alone          # somebody from a group is in LiChat
        if self.composing and self.alone:
            self.net = "fediverse"                       # there is no other
        elif self.composing and not choice or not self.composing and self.net != "lichat":
            self.net = "lichat"
            self.net_lichat.set_active(True)
        self.net_line.set_visible(choice)
        fedi = self.fedi_here()
        (self.pane.add_css_class if fedi else self.pane.remove_css_class)("lichat-fedi")
        self.fedi_words.set_visible(fedi and self.composing)
        words = "Fediverse-Nachricht" if fedi else self.staged_words()
        sounds = getattr(self, "sound_bar", None) is not None           # then the input says how it goes out, and there is no „+“ (sound_look)
        if not sounds:
            self.input.placeholder.set_label(words)
        self.input.view.update_property([Gtk.AccessibleProperty.LABEL], ["Fediverse-Nachricht, unverschlüsselt" if fedi else "Nachricht"])
        self.input.view.set_extra_menu(None if fedi else self.input.extra)
        self.input.plain = fedi
        self.attach_button.set_visible(not sounds and (not fedi or self.masto_photos()))
        self.contact_button.set_visible(not fedi)
        self.to_entry.set_placeholder_text("Eine Adresse, zum Beispiel max@b.example" if fedi else "Benutzernamen, durch Komma getrennt")
        if not self.composing and is_masto(self.current) and self.current != getattr(self, "fedi_open_in", None):
            self.masto_open(self.current)
        if self.composing or self.current != getattr(self, "fedi_open_in", None):
            self.fedi_open.clear()
            self.fedi_open_in = None if self.composing else self.current

    def fedi_title(self, cid):
        """Under the name, always there: the whole address and what this net is."""
        if cid is not None:
            self.title_box.append(Gtk.Label(label=self.account.chats[cid]["adresse"], css_classes=["lichat-subtitle"], ellipsize=Pango.EllipsizeMode.MIDDLE))
        elif self.masto and self.account.through_masto():
            self.title_box.append(Gtk.Label(label=f"Du schreibst als {self.masto.me}", css_classes=["lichat-subtitle"], ellipsize=Pango.EllipsizeMode.MIDDLE))
        self.title_box.append(Gtk.Label(label=OPEN_LINE, css_classes=["lichat-fedi-open"]))

    def fedi_note(self, cid):
        """Why nothing can be written here, or None."""
        account, chat = self.account, self.account.chats[cid]
        if is_masto(cid):
            return self.masto_note(cid)
        if account.fedi_can_write(cid) or chat.get("weg"):            # „weg“ has its grey line already
            return None
        if account.fedi_ready():
            return "Du hast diese Person oder ihren Server blockiert."
        return "Das Fediverse ist bei dir ausgeschaltet. Dieses Gespräch bleibt lesbar." if account.fedi_possible \
            else "Dein Server ist nicht mit dem Fediverse verbunden. Dieses Gespräch bleibt lesbar."

    # ------------------------------------------------------------------------------------------ writing

    def fedi_send(self, silent=False, later=None, effect=None):
        account, text, cid = self.account, self.input.get_text().strip(), self.current
        if silent or later or effect or getattr(self, "staged", None) and not is_masto(cid):
            self.show_notice(NOT_HERE)
            return
        if not text and not (is_masto(cid) and self.staged):
            return
        if self.composing:
            typed = self.to_entry.get_text().strip()
            if not typed:
                self.show_notice("An wen? Eine Adresse eintragen, zum Beispiel max@b.example.")
                return
            self.input.set_sensitive(False)

            def found(cid, error):
                self.input.set_sensitive(True)
                self.input.grab_focus()
                self.show_notice(error)
                if error:
                    return
                self.composing, self.current = False, cid
                self._draft_cid = cid                 # what is typed belongs to the conversation that opens now
                self.fill_list()
                self.show_conversation()
                self.fedi_send()
            self.worker.do(lambda: account.fedi_start(account.fedi_search(typed)), found)
            return
        if is_masto(cid):
            self.masto_send()
            return
        begun = account.draft(cid)
        self.input.set_text("")
        self.input.grab_focus()

        def sent(_message, error):
            if error and not any(m.get("text") == text for m in account.chats.get(cid, {}).get("messages", [])[-3:]):
                self.input.set_text(text)                # too long, blocked meanwhile …: nothing typed is lost
            self.show_notice(error)
            self.fill_list()
            self.show_conversation()
        self.worker.do(lambda: account.fedi_send(cid, text, changed=self.upload_moved, begun=begun), sent)

    def fedi_failed(self, cid, message):
        """„Nicht zugestellt“ with the reason; a click sends it again."""
        given_up = message.get("gescheitert")
        text = f"Nicht zugestellt: {why(given_up)}\nErneut senden" if given_up else "Wird gleich noch einmal versucht" if message.get("warten_bis") \
            else "Nicht gesendet – klicken zum Wiederholen"
        label = Gtk.Label(label=text, wrap=True, justify=Gtk.Justification.RIGHT, xalign=1, max_width_chars=44)
        retry = Gtk.Button(child=label, css_classes=["flat", "lichat-failed"], halign=Gtk.Align.END, sensitive=self.account.fedi_can_write(cid))
        account, mid = self.account, message["mid"]
        retry.connect("clicked", lambda *_: self.worker.do(lambda: account.fedi_retry(cid, mid, changed=self.upload_moved),
                                                           lambda _r, error: (self.show_notice(error), self.fill_list(), self.show_conversation())))
        return retry

    # ------------------------------------------------------------------------------------------ one message

    def fedi_bubble(self, m, mine):
        """Text as it is – no signs are formatted, nothing is loaded. Behind a content warning nothing shows before a click."""
        side = Gtk.Align.END if mine else Gtk.Align.START
        colour = "lichat-mine" if mine else "lichat-theirs"
        covered = bool(m.get("hinweis")) and m.get("mid") not in self.fedi_open
        column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, halign=side)
        if m.get("hinweis"):
            toggle = Gtk.Button(css_classes=["lichat-bubble", colour, "lichat-fedi-hint"], halign=side)
            words = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            words.append(Gtk.Label(label=f"Inhaltswarnung: {m['hinweis']}", wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR, xalign=0, max_width_chars=44))
            words.append(Gtk.Label(label="Anzeigen" if covered else "Verbergen", xalign=0, css_classes=["lichat-fedi-hint-do"]))
            toggle.set_child(words)
            toggle.connect("clicked", lambda *_: (self.fedi_open.symmetric_difference_update({m["mid"]}), self.stay_at(m["mid"], covered), self.show_conversation()))
            column.append(toggle)
        if covered:
            return column
        text, last, marked = m.get("text") or "", 0, ""
        for start, end, target in find_links(text):
            marked += GLib.markup_escape_text(text[last:start]) + f'<a href="{GLib.markup_escape_text(target)}">{GLib.markup_escape_text(text[start:end])}</a>'
            last = end
        marked += GLib.markup_escape_text(text[last:])
        if text.strip():
            label = Gtk.Label(wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR, xalign=0, selectable=True, max_width_chars=48,
                              css_classes=["lichat-bubble", colour], halign=side, margin_top=2)
            label.set_markup(marked)
            column.append(snug(label, limited=False))
        if m.get("gekuerzt"):
            column.append(small("Gekürzt, die Nachricht war sehr lang."))
        for index, link in enumerate(m.get("anhaenge") or []):
            if link.get("lokal") or link.get("vorschau_url"):
                column.append(self.masto_picture(self.current, m, index, side))
                continue
            name, where = LINK_NAMES[link["art"]], server_of(link)
            row = Gtk.Button(css_classes=["lichat-bubble", colour, "lichat-fedi-link"], halign=side, tooltip_text=link["url"])
            words = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            words.append(Gtk.Label(label=f"{name} auf {where} öffnen …", xalign=0, wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR, max_width_chars=44))
            if link["alt"].strip():
                words.append(Gtk.Label(label=link["alt"].strip(), xalign=0, wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR, max_width_chars=44, lines=4,
                                       ellipsize=Pango.EllipsizeMode.END, css_classes=["lichat-fedi-alt"]))
            row.set_child(words)
            row.connect("clicked", lambda _b, l=link: self.ask_fedi_link(l))
            column.append(row)
        return column

    def ask_fedi_link(self, link):
        dialog = Adw.AlertDialog(heading="Im Browser öffnen?", body=f"{link['url']}\n\n{server_of(link)} erfährt dabei deine Internet-Adresse.")
        dialog.add_response("nein", "Abbrechen")
        dialog.add_response("ja", "Öffnen")
        dialog.set_response_appearance("ja", Adw.ResponseAppearance.SUGGESTED)
        dialog.connect("response", lambda _d, answer: answer == "ja" and oeffnen.link(link["url"], self, self.show_notice))
        self.fedi_dialog = dialog
        dialog.present(self)

    def fedi_message_menu(self, cid, message, box, popover):
        """What there is: copying and deleting here; with one's own Mastodon account more."""
        if is_masto(cid):
            for label, action, red in self.masto_entries(cid, message):
                button = Gtk.Button(label=label, css_classes=["flat"] + (["lichat-destructive"] if red else []))
                button.connect("clicked", lambda _b, act=action: (popover.popdown(), act()))
                box.append(button)
            return
        entries = [("Löschen", lambda: self.worker.do(lambda: self.account.delete_message(cid, message["mid"]),
                                                       lambda *_: (self.fill_list(), self.show_conversation())))]
        if message.get("text"):
            entries.insert(0, ("Kopieren", lambda: self.get_clipboard().set(message["text"])))
        for label, action in entries:
            button = Gtk.Button(label=label, css_classes=["flat"] + (["lichat-destructive"] if label == "Löschen" else []))
            button.connect("clicked", lambda _b, act=action: (popover.popdown(), act()))
            box.append(button)

    # ------------------------------------------------------------------------------------------ people

    def fedi_info(self, button):
        from .app import avatar
        account, cid = self.account, self.current
        chat = account.chats[cid]
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, margin_start=14, margin_end=14, margin_top=12, margin_bottom=12)
        face = avatar(account.title(cid), 64, None)
        face.set_halign(Gtk.Align.CENTER)
        box.append(face)
        box.append(Gtk.Label(label=account.title(cid), css_classes=["lichat-title"], wrap=True, max_width_chars=34))
        box.append(Gtk.Label(label=chat["adresse"], css_classes=["lichat-subtitle"], selectable=True, wrap=True, wrap_mode=Pango.WrapMode.CHAR, max_width_chars=34))
        where = "" if is_masto(cid) else chat["wer"].split("/")[2]
        if where and where != chat["adresse"].partition("@")[2]:
            box.append(Gtk.Label(label=f"Der Account liegt auf {where}.", css_classes=["lichat-subtitle"], wrap=True, max_width_chars=34))
        box.append(Gtk.Label(label=OPEN_LINE, css_classes=["lichat-fedi-open"]))
        box.append(small(f"{READ_BY} Den Namen hat die Person selbst gewählt, verlass dich auf die Adresse.",
                         max_width_chars=34))
        mute = Gtk.CheckButton(label="Mitteilungen stummschalten", active=bool(chat.get("stumm")))
        mute.connect("toggled", lambda c: account.mute(cid, c.get_active()))
        box.append(mute)
        box.append(self.tone_choice(cid, button.popdown))
        box.append(self.date_button(button.popdown))
        if is_masto(cid):
            self.masto_people(box, button, cid)
            button.set_popover(Gtk.Popover(child=box))
            return
        servers = sorted({where.partition(":")[0], chat["adresse"].partition("@")[2]})
        for whom, name in [(chat["adresse"], chat["adresse"])] + [(s, f"Alle von {s}") for s in servers]:
            blocked = whom in account.fedi_blocked
            block = Gtk.Button(label=f"{name} {'nicht mehr blockieren' if blocked else 'blockieren'}", css_classes=["flat", "lichat-remove"], halign=Gtk.Align.START,
                               sensitive=account.fedi_ready())
            block.get_child().set_ellipsize(Pango.EllipsizeMode.MIDDLE)
            block.connect("clicked", lambda _b, w=whom, on=not blocked: (button.popdown(), self.worker.do(
                lambda: account.fedi_block(w, on, chat["wer"]), lambda _r, error: (self.show_notice(error), self.fill_list(), self.show_conversation()))))
            box.append(block)
        button.set_popover(Gtk.Popover(child=box))

    def fedi_waiting(self):
        """Requests that can be answered: while it is off they wait unseen."""
        return self.account.fedi_requests if self.account.fedi_ready() else []

    def fedi_request_rows(self, rows, show):
        """In „Anfragen“: who wrote for the first time. No text before it is accepted."""
        account = self.account
        waiting = self.fedi_waiting()
        if waiting:
            rows.append(Gtk.Label(label="Aus dem Fediverse · unverschlüsselt", xalign=0, css_classes=["lichat-fedi-open"]))
        for cid in waiting:
            chat = account.chats[cid]
            one = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            one.append(Gtk.Label(label=account.title(cid), xalign=0, css_classes=["lichat-name"], wrap=True))
            one.append(small(chat["adresse"]))
            if chat["messages"]:
                one.append(small(f"seit {time.strftime('%d.%m.%Y, %H:%M', time.localtime(chat['messages'][0]['at']))}"))
            line = Gtk.Box(spacing=6, margin_top=4)
            for label, look, job in (("Annehmen", ["lichat-fedi-accept"], lambda c=cid: account.fedi_accept(c) or c),
                                     ("Löschen", ["flat"], lambda c=cid: account.fedi_decline(c)),
                                     ("Blockieren", ["flat", "lichat-remove"], lambda c=chat: account.fedi_block(c["adresse"], who=c["wer"]) and None)):
                button = Gtk.Button(label=label, css_classes=look)
                if is_masto(cid) and label == "Blockieren":
                    button.connect("clicked", lambda _b, people=account.members(cid): self.masto_block(people[0], then=show))
                else:
                    button.connect("clicked", lambda _b, j=job, li=line: (li.set_sensitive(False), self.worker.do(j, show)))
                line.append(button)
            one.append(line)
            rows.append(one)

    # ------------------------------------------------------------------------------------------ settings

    def offer_fedi(self):
        """In the menu once my server has the bridge, and as long as mine is on."""
        wanted = self.account.fedi_possible or bool(self.account.fedi.get("an"))
        if wanted != self.fedi_in_menu:
            named = [self.main_menu.get_item_attribute_value(i, "action", None) for i in range(self.main_menu.get_n_items())]
            at = [v.get_string() if v else "" for v in named]
            if wanted:
                self.main_menu.insert(at.index("win.name"), "Fediverse …", "win.fediverse")
            else:
                self.main_menu.remove(at.index("win.fediverse"))
            self.fedi_in_menu = wanted

    def show_fedi(self):
        if self.account.fedi.get("an") or self.account.fedi.get("pause"):
            self.fedi_settings()
        else:
            self.ask_fedi_on()

    def ask_fedi_on(self):
        account = self.account
        dialog = Adw.AlertDialog(heading="Fediverse einschalten?", body=(
            "Das Fediverse ist ein Netz aus vielen unabhängigen Servern, zum Beispiel Mastodon. Du kannst dort mit einzelnen Personen schreiben.\n\n"
            "Dein Name und deine Adresse werden öffentlich. Nachrichten ins Fediverse sind nicht Ende-zu-Ende-verschlüsselt. Dein Server und der andere Server können sie lesen.\n\n"
            "Deine Gespräche in LiChat bleiben verschlüsselt und getrennt davon."))
        name = Gtk.Entry(text=account.fedi.get("name") or account.display(account.username), placeholder_text="Öffentlicher Name", max_length=40, input_hints=Gtk.InputHints.UPPERCASE_WORDS)
        name.update_property([Gtk.AccessibleProperty.LABEL], ["Öffentlicher Name"])
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        box.append(small("Öffentlicher Name"))
        box.append(name)
        dialog.set_extra_child(box)
        dialog.add_response("nein", "Abbrechen")
        dialog.add_response("ja", "Einschalten")

        def answered(_d, answer):
            if answer != "ja":
                return
            wanted = name.get_text()

            def on(_state, error):
                self.show_notice(error)
                if not error:
                    self.fill_list()
                    self.show_conversation()
                    self.fedi_settings()
            self.worker.do(lambda: account.fedi_on(wanted), on)
        dialog.connect("response", answered)
        self.fedi_dialog = dialog
        dialog.fedi_name = name
        dialog.present(self)

    def fedi_settings(self):
        account = self.account
        dialog = Adw.AlertDialog(heading="Fediverse", body="" if not account.fedi.get("an") else "Unter dieser Adresse bist du dort erreichbar. Nachrichten sind unverschlüsselt.")
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        note = small("", "lichat-notice", visible=False)

        def again(_result, error):
            note.set_label(error or "")
            note.set_visible(bool(error))
            box.set_sensitive(True)
            self.fill_list()
            self.show_conversation()
            fill()

        def do(job):
            box.set_sensitive(False)
            self.worker.do(job, again)

        def delete():
            button = Gtk.Button(label="Profil endgültig löschen …", css_classes=["flat", "lichat-remove"], halign=Gtk.Align.START)
            button.connect("clicked", lambda *_: (dialog.force_close(), self.ask_fedi_delete()))
            return button

        def fill():
            while (child := box.get_first_child()) is not None:
                box.remove(child)
            state = account.fedi
            if not state.get("an"):               # a pause, or deleted meanwhile on another device
                if state.get("pause"):
                    box.append(small(f"Ausgeschaltet. Unter {state.get('adresse', '')} bist du nicht zu finden. Dein Server hebt dein Profil auf, damit deine Kontakte dich "
                                     "nach dem Einschalten wieder erreichen."))
                on = Gtk.Button(label="Einschalten …", css_classes=["flat", "lichat-choice"], halign=Gtk.Align.START)
                on.connect("clicked", lambda *_: (dialog.force_close(), self.ask_fedi_on()))
                box.append(on)
                if state.get("pause"):
                    box.append(delete())
                box.append(note)
                return
            line = Gtk.Box(spacing=8)
            line.append(Gtk.Label(label=state.get("adresse", ""), selectable=True, hexpand=True, xalign=0, wrap=True, wrap_mode=Pango.WrapMode.CHAR, css_classes=["lichat-name"]))
            copy = Gtk.Button(label="Kopieren", css_classes=["flat"], valign=Gtk.Align.CENTER)
            copy.connect("clicked", lambda *_: self.get_clipboard().set(account.fedi.get("adresse", "")))
            line.append(copy)
            box.append(line)
            box.append(small("Öffentlicher Name"))
            line = Gtk.Box(spacing=8)
            name = Gtk.Entry(text=state.get("name", ""), max_length=40, hexpand=True, input_hints=Gtk.InputHints.UPPERCASE_WORDS)
            name.update_property([Gtk.AccessibleProperty.LABEL], ["Öffentlicher Name"])
            change = Gtk.Button(label="Ändern", css_classes=["flat"], sensitive=False)
            name.connect("changed", lambda e: change.set_sensitive(e.get_text().strip() not in ("", account.fedi.get("name"))))
            change.connect("clicked", lambda *_: do(lambda t=name.get_text(): account.fedi_on(t)))
            name.connect("activate", lambda *_: change.get_sensitive() and change.emit("clicked"))
            line.append(name)
            line.append(change)
            box.append(line)
            for whom in account.fedi_blocked:
                line = Gtk.Box(spacing=8)
                line.append(small(f"Blockiert: {whom}", hexpand=True))
                free = Gtk.Button(label="Zulassen", css_classes=["flat"], valign=Gtk.Align.CENTER)
                free.connect("clicked", lambda _b, w=whom: do(lambda: account.fedi_block(w, False)))
                line.append(free)
                box.append(line)
            off = Gtk.Button(label="Fediverse ausschalten …", css_classes=["flat", "lichat-choice"], halign=Gtk.Align.START)
            off.connect("clicked", lambda *_: (dialog.force_close(), self.ask_fedi_off()))
            box.append(off)
            box.append(delete())
            box.append(note)
        fill()
        dialog.set_extra_child(box)
        dialog.add_response("fertig", "Fertig")
        self.fedi_dialog = dialog
        dialog.present(self)

    def ask_fedi_off(self):
        self.ask_fedi_leave("Fediverse ausschalten?", (
            "Du bist dort nicht mehr zu finden und bekommst keine Nachrichten von dort. Deine Gespräche bleiben hier lesbar.\n\n"
            "Schaltest du es wieder ein, erreichen dich deine Kontakte wie vorher. Dafür behält dein Server deinen öffentlichen Namen, deinen Schlüssel und "
            "verschlüsselt die Eingänge der Server, mit denen du Kontakt hattest."), "Ausschalten", self.account.fedi_off)

    def ask_fedi_delete(self):
        self.ask_fedi_leave("Profil endgültig löschen?", (
            f"Dein Server bittet die anderen Server, dein Profil zu löschen. Auf manchen Servern kannst du als {self.account.fedi.get('adresse', '')} danach niemanden mehr "
            "erreichen, auch wenn du das Fediverse wieder einschaltest.\n\n"
            "Was andere Server schon haben, lässt sich nicht sicher zurückholen. Deine Gespräche bleiben hier lesbar."), "Endgültig löschen", self.account.fedi_delete, True)

    def ask_fedi_leave(self, heading, body, yes, job, red=False):
        dialog = Adw.AlertDialog(heading=heading, body=body)
        dialog.add_response("nein", "Abbrechen")
        dialog.add_response("ja", yes)
        if red:
            dialog.set_response_appearance("ja", Adw.ResponseAppearance.DESTRUCTIVE)
            dialog.set_default_response("nein")          # Enter never removes anything
        dialog.set_close_response("nein")
        dialog.connect("response", lambda _d, answer: answer == "ja" and self.worker.do(
            job, lambda _r, error: (self.show_notice(error), self.fill_list(), self.show_conversation())))
        self.fedi_dialog = dialog
        dialog.present(self)
