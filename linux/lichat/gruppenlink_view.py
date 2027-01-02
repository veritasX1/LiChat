"""A link into a group, in the window (gruppenlink.py, 34cf8ab6): making and passing it on, asking to be let in, and who waits for an answer.
And lichat:// links from outside, out of a web page: they only ever ask. The words are those of Android."""

import time

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib, Gtk, Pango  # noqa: E402

from .account import Account, write_private  # noqa: E402
from .formatting import contact_name, group_invited, invited_words  # noqa: E402

ABOUT = "Wer den Link öffnet, kann um Beitritt bitten. Schick ihn nur Leuten, die in die Gruppe sollen, denn jeder kann ihn weitergeben. Im Link stehen der Name der Gruppe, dein Name und dein Server."
CONFIRM = "Du entscheidest bei jeder Person. Wer schon einmal entfernt wurde, muss immer warten."
TAKE_BACK = "Wer den Link hat, kommt damit nicht mehr in die Gruppe. Offene Bitten verfallen. Wer schon dabei ist, bleibt."
WHO_WAITS = "Den Namen wählt jeder selbst, verlass dich auf die Adresse darunter. Wer abgelehnt wird, erfährt davon nichts."

# 3f42b407: a link into a group or to a contact, but no account yet
NEEDS_ACCOUNT = "Dafür brauchst du einen LiChat-Account. Bitte die Person, die dir den Link geschickt hat, um eine Einladung. "
AFTERWARDS = {"gruppe": "Nach dem Anmelden siehst du die Gruppe von selbst.", "kontakt": "Nach dem Anmelden kannst du die Person hinzufügen."}
NO_INVITATION = {"gruppe": "Das ist ein Gruppenlink, keine Einladung zu LiChat. ", "kontakt": "Das ist ein Kontakt, keine Einladung zu LiChat. "}
UNKNOWN = "Der Link ist unvollständig, oder LiChat kennt ihn nicht."
KEEP_S = 30 * 86400


def small(text, *css):
    return Gtk.Label(label=text, xalign=0, wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR, css_classes=list(css) or ["lichat-subtitle"])


def qr_area(text, side=220, label="QR-Code"):
    from .qrcodegen import QrCode
    qr = QrCode.encode_text(text, QrCode.Ecc.LOW)
    size = qr.get_size() + 8

    def draw(_area, cr, width, height):
        scale = min(width, height) / size
        cr.set_source_rgb(1, 1, 1)
        cr.paint()
        cr.set_source_rgb(0, 0, 0)
        for y in range(qr.get_size()):
            for x in range(qr.get_size()):
                if qr.get_module(x, y):
                    cr.rectangle((x + 4) * scale, (y + 4) * scale, scale + 0.3, scale + 0.3)
        cr.fill()
    area = Gtk.DrawingArea(content_width=side, content_height=side, halign=Gtk.Align.CENTER, css_classes=["lichat-qr"])
    area.set_draw_func(draw)
    area.update_property([Gtk.AccessibleProperty.LABEL], [label])
    return area


class GroupLinkUI:
    """Part of the window."""

    glink_dialog = None

    # ------------------------------------------------------------------------------------------ my link

    def show_group_link(self, cid):
        page = self.glink_page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18, margin_start=18, margin_end=18, margin_top=12, margin_bottom=24)
        view = Adw.ToolbarView(content=Gtk.ScrolledWindow(child=page, hscrollbar_policy=Gtk.PolicyType.NEVER, propagate_natural_height=True))
        view.add_top_bar(Adw.HeaderBar())
        dialog = self.glink_dialog = Adw.Dialog(title="Einladungslink", content_width=420, child=view)
        self.glink_cid, self.glink_busy, self.glink_said, self.glink_ask, self.glink_week = cid, False, "", True, False
        dialog.connect("closed", lambda d: self.glink_dialog is d and setattr(self, "glink_dialog", None))
        self.draw_group_link()
        dialog.present(self)

    def glink_job(self, job):
        if self.glink_busy:
            return
        account, cid, dialog = self.account, self.glink_cid, self.glink_dialog
        self.glink_busy, self.glink_said = True, ""
        self.glink_page.set_sensitive(False)

        def done(_result, error):
            if self.glink_dialog is dialog and dialog is not None:
                self.glink_busy, self.glink_said = False, error or ""
                self.draw_group_link()
            else:
                self.show_notice(error)
            self.fill_list()
        self.worker.do(lambda: job(account, cid), done)

    def draw_group_link(self):
        page, account, cid = self.glink_page, self.account, self.glink_cid
        page.set_sensitive(True)
        while (child := page.get_first_child()) is not None:
            page.remove(child)
        with account.lock:
            link = account.group_link(cid) if cid in account.chats else None
        self.glink_dialog.set_content_height(560 if link else 380)
        if self.glink_said:
            page.append(small(self.glink_said, "error"))
        rows = Gtk.ListBox(css_classes=["boxed-list"], selection_mode=Gtk.SelectionMode.NONE)
        ask = Adw.SwitchRow(title="Beitritt bestätigen", subtitle=CONFIRM, active=link["bestaetigen"] if link else self.glink_ask)
        rows.append(ask)
        if not link:
            page.append(small(ABOUT))
            ask.connect("notify::active", lambda s, _p: setattr(self, "glink_ask", s.get_active()))
            week = Adw.SwitchRow(title="Nur eine Woche gültig", active=self.glink_week)
            week.connect("notify::active", lambda s, _p: setattr(self, "glink_week", s.get_active()))
            rows.append(week)
            page.append(rows)
            make = Gtk.Button(label="Link erstellen", css_classes=["suggested-action", "pill"], halign=Gtk.Align.CENTER)
            make.connect("clicked", lambda *_: self.glink_job(lambda a, c, how=(self.glink_ask, 7 if self.glink_week else 0): a.make_group_link(c, *how)))
            page.append(make)
            return
        page.append(qr_area(link["uri"], 240, f"QR-Code für die Gruppe {account.title(cid)}"))
        until = time.strftime("Gültig bis %d.%m.%Y, %H:%M", time.localtime(link["bis"])) if link["bis"] else "Gültig, bis du ihn zurückziehst"
        note = small(until)
        note.set_xalign(0.5)
        page.append(note)
        ways = Gtk.Box(spacing=8, halign=Gtk.Align.CENTER)
        copy = Gtk.Button(label="Link kopieren", css_classes=["suggested-action"])
        copy.connect("clicked", lambda b: (self.get_clipboard().set(link["link"]), b.set_label("Link kopiert")))
        send = Gtk.Button(label="In LiChat senden …")
        send.connect("clicked", lambda *_: (self.glink_dialog.close(), self.pick_chat("Einladungslink senden an", lambda to: self.keep_and_send(
            to, lambda: account.send(to, link["link"], defer=True), lambda _r, error: (self.show_notice(error), self.fill_list(), self.show_conversation())))))
        ways.append(copy)
        ways.append(send)
        page.append(ways)
        ask.connect("notify::active", lambda s, _p: self.glink_job(lambda a, c, on=s.get_active(): a.set_group_link(c, on)))
        page.append(rows)
        page.append(small(ABOUT))
        back = Gtk.Button(label="Link zurückziehen", css_classes=["flat", "lichat-remove"], halign=Gtk.Align.START)
        back.connect("clicked", lambda *_: self.ask_out("Link zurückziehen?", TAKE_BACK, "Zurückziehen", lambda: self.glink_job(lambda a, c: a.drop_group_link(c))))
        page.append(back)

    # ------------------------------------------------------------------------------------------ who wants in: part of „Anfragen“

    def join_rows(self, rows, show):
        account = self.account
        waiting = account.joins()
        if waiting:
            rows.append(small(WHO_WAITS))
        for join in waiting:
            one = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            one.append(small(join["anzeige"] or join["name"].partition("@")[0], "lichat-name"))
            one.append(small(account.full_name(join["name"])))
            one.append(small(f"möchte in die Gruppe „{account.title(join['chat'])}“"))
            if join["draussen"]:
                one.append(small("Wurde dort schon einmal entfernt.", "error"))
            line = Gtk.Box(spacing=6, margin_top=4)
            for label, look, job in (("Zustimmen", ["suggested-action"], lambda j=join["id"]: account.accept_join(j) and None),
                                     ("Löschen", ["flat"], lambda j=join["id"]: account.decline_join(j)),
                                     ("Blockieren", ["flat", "lichat-remove"], lambda j=join["id"]: account.decline_join(j, block=True))):
                button = Gtk.Button(label=label, css_classes=look)
                button.connect("clicked", lambda _b, j=job, li=line: (li.set_sensitive(False), self.worker.do(j, show)))
                line.append(button)
            one.append(line)
            rows.append(one)

    # ------------------------------------------------------------------------------------------ I want in

    def group_card(self, message, mine):
        """A message that is only a link into a group: which one, and „Ansehen“ – what is asked for stands there."""
        name = group_invited(message["text"])
        card = Gtk.Box(spacing=10, css_classes=["lichat-bubble", "lichat-mine" if mine else "lichat-theirs", "lichat-contact"], halign=Gtk.Align.END if mine else Gtk.Align.START, margin_top=2)
        text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER)
        text.append(Gtk.Label(label=name or "Gruppe", xalign=0, css_classes=["lichat-name"], ellipsize=Pango.EllipsizeMode.END, max_width_chars=28, tooltip_text=name or None))
        text.append(Gtk.Label(label="Einladung in eine Gruppe", xalign=0, css_classes=["lichat-contact-kind"]))
        card.append(text)
        if not mine:
            look = Gtk.Button(valign=Gtk.Align.CENTER, tooltip_text=f"Einladung in die Gruppe {name} ansehen" if name else "Einladung in eine Gruppe ansehen")
            look.connect("clicked", lambda *_: self.offer_group(message["text"].strip()))
            card.append(look)
            self.group_looks = [*(x for x in getattr(self, "group_looks", []) if x[0].get_root()), (look, message["text"].strip())]
            self.group_look(*self.group_looks[-1])
        return card

    def group_look(self, look, text):
        label = "Bitte gesendet" if self.account.waits_for(text) else "Ansehen"
        if look.get_label() != label:
            look.set_label(label)

    def offer_group(self, text):
        """What the link says, and „Um Beitritt bitten“ – nothing leaves before that."""
        account = self.account

        def looked(link, error):
            if error:
                self.show_notice(error)
                return
            if link["chat"]:
                self.open_chat(link["chat"])
                return
            who = account.display(link["name"])
            whole = account.full_name(link["name"])
            inviter = who if who == whole else f"{who} ({whole})"
            ask = self.group_dialog = Adw.AlertDialog(
                heading=f"In die Gruppe „{link['gruppe']}“?" if link["gruppe"] else "In diese Gruppe?",
                body=(f"Eingeladen hat {inviter}. " if link["geprueft"] else f"Als einladende Person steht {inviter} im Link. Das kann LiChat nicht prüfen. ")
                     + "Mit deiner Bitte gehen dein Name und deine Adresse mit. In der Gruppe sehen dich dann alle, die dabei sind."
                     + ("\n\nDu hast schon gebeten und wartest auf Zustimmung." if link["wartet"] else ""))
            ask.add_response("nein", "Abbrechen")
            ask.add_response("ja", "Noch einmal bitten" if link["wartet"] else "Um Beitritt bitten")
            ask.set_response_appearance("ja", Adw.ResponseAppearance.SUGGESTED)
            ask.set_close_response("nein")
            ask.set_default_response("nein")
            ask.connect("response", lambda _d, answer: answer == "ja" and self.worker.do(lambda: account.ask_to_join(text), sent))
            ask.present(self)

        def sent(cid, error):
            self.show_notice(error)
            self.fill_list()
            if cid:
                self.open_chat(cid)
        self.worker.do(lambda: account.look_at_link(text), looked)

    def offer_joining(self):
        for look in getattr(self, "group_looks", []):
            self.group_look(*look)
        """The line above the conversations while I wait somewhere."""
        waiting = self.account.joining
        self.joining_button.set_label(f"Wartet auf Zustimmung: {waiting[0]['gruppe'] or 'Gruppe'}" if len(waiting) == 1 else f"Wartet auf Zustimmung in {len(waiting)} Gruppen")
        self.joining_button.set_visible(bool(waiting) and self.filter == "alle")

    def show_joining(self):
        account = self.account
        dialog = self.joining_dialog = Adw.AlertDialog(heading="Wartet auf Zustimmung", body="Stimmt jemand zu, erscheint die Gruppe in deiner Liste. Eine Ablehnung erfährst du nicht.")
        rows = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        for one in account.joining:
            line = Gtk.Box(spacing=8)
            text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True)
            text.append(small(one["gruppe"] or "Gruppe", "lichat-name"))
            text.append(small(f"{account.display(one['von'])}, {time.strftime('%d.%m.%Y, %H:%M', time.localtime(one['seit']))}"))
            stop = Gtk.Button(label="Nicht mehr warten", css_classes=["flat"], valign=Gtk.Align.CENTER)
            stop.connect("clicked", lambda _b, i=one["id"]: (dialog.force_close(), self.worker.do(lambda: account.forget_joining(i), lambda *_: self.fill_list())))
            line.append(text)
            line.append(stop)
            rows.append(line)
        dialog.set_extra_child(rows)
        dialog.add_response("fertig", "Fertig")
        dialog.present(self)

    # ------------------------------------------------------------------------------------------ a link, but no account yet (3f42b407)

    @staticmethod
    def link_named(text):
        """(kind, whose or which) of a link that needs an account and can wait for one, or None."""
        text = text.strip()
        if (group := group_invited(text)) is not None:
            return "gruppe", invited_words(group)
        name = contact_name(text)
        return ("kontakt", f"Kontakt „{name}“") if name else None

    def keep_link(self, text):
        """Only on this device, until there is an account: an invitation may take days."""
        self.folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        write_private(self.folder / "wartender-link.txt", text.strip().encode())

    def forget_link(self):
        (self.folder / "wartender-link.txt").unlink(missing_ok=True)

    def kept_link(self):
        """The link as it came, or None."""
        kept = self.folder / "wartender-link.txt"
        try:
            text = kept.read_text()
            if time.time() - kept.stat().st_mtime < KEEP_S and self.link_named(text):
                return text
        except FileNotFoundError:
            return None
        except (OSError, ValueError):
            pass
        self.forget_link()
        return None

    def link_waits(self):
        """What the start page says about it, or None."""
        text = self.kept_link()
        if text is None:
            return None
        kind, title = self.link_named(text)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, css_classes=["card", "lichat-link-waits"])
        for words, css in ((title, "heading"), (NEEDS_ACCOUNT + AFTERWARDS[kind], "lichat-words")):
            box.append(Gtk.Label(label=words, xalign=0, wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR, max_width_chars=54, css_classes=[css]))
        drop = Gtk.Button(label="Link verwerfen", css_classes=["flat", "lichat-link"], halign=Gtk.Align.START)
        drop.connect("clicked", lambda *_: (self.forget_link(), self.show_setup()))
        box.append(drop)
        return box

    def link_later(self):
        """From show_main: signed in now – the link is offered as if it had just been opened, and nothing is asked of anybody before that."""
        if self.only_lichat() is None or self.kept_link() is None:
            return

        def offer():
            if self.get_visible_dialog() is not None or not self.settings["erklaert"]:
                return True                   # what is explained first
            text, account = self.kept_link(), self.only_lichat()
            if text and account is not None:
                self.forget_link()
                if self.link_named(text)[0] == "gruppe":
                    self.offer_group(text)
                elif contact_name(text) not in (account.username, account.invited_by) or \
                        Account.parse_link(text).get("adresse") not in (None, account.device.home):          # who invited me is there already
                    self.offer_contact(text)
            return False
        GLib.timeout_add(400, offer)

    # ------------------------------------------------------------------------------------------ from outside

    def link_from_outside(self, text):
        """lichat://… out of a web page or a mail: anybody can put one there, so it is only shown, and asked."""
        what = Account.parse_link(text)
        waits = self.link_named(text)
        if waits and self.only_lichat() is None:
            self.keep_link(text)
            if self.account is None:
                self.show_setup()
            else:                             # only Mastodon so far
                ask = self.group_dialog = Adw.AlertDialog(heading=waits[1], body=NEEDS_ACCOUNT + AFTERWARDS[waits[0]])
                ask.add_response("nein", "Später")
                ask.add_response("ja", "Einladung eintragen")
                ask.set_close_response("nein")
                ask.connect("response", lambda _d, answer: answer == "ja" and self.show_invitation())
                ask.present(self)
            return
        if self.account is None:
            if what is None or what["art"] == "kontakt":
                self.show_setup(UNKNOWN)
            elif what["art"] == "einladung":
                self.start_fields()
                self.f_invite.set_text(text)
                self.show_invitation()          # no server is asked before the person goes on
            return
        if what is None:
            self.show_notice(UNKNOWN)
        elif what["art"] == "gruppe":
            self.offer_group(text)
        elif what["art"] == "kontakt":
            self.offer_contact(text)
        elif what["art"] == "einladung":
            self.show_notice("Das ist eine Einladung für einen neuen Account. Du hast hier schon einen.")
        else:
            self.show_notice("Ein neues Gerät verbindest du in den Einstellungen unter „Geräte“.")
