"""Polls in the window (f076, 804a35ed): the card in the conversation, making one, and who chose what. The rules are in umfrage.py."""

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib, Gtk, Pango  # noqa: E402

from . import umfrage  # noqa: E402

WIDTH = 260
SIGN = "lichat-umfrage-symbolic"


def votes_text(n):
    return "1 Stimme" if n == 1 else f"{n} Stimmen"


def people_text(n):
    return "Noch keine Stimme" if not n else "1 Person hat abgestimmt" if n == 1 else f"{n} Personen haben abgestimmt"


def _said(widget, text):
    widget.update_property([Gtk.AccessibleProperty.LABEL], [text])


class PollUI:
    """Mixed into app.Window – uses its account, worker, show_notice, show_conversation."""

    poll_focus = poll_maker = poll_votes = None
    polls_going = ()                    # what was clicked there is on its way right now

    # ------------------------------------------------------------------------------------------ the card

    def poll_card(self, cid, message, mine):
        account, poll, mid = self.account, message["umfrage"], message.get("mid")
        counted, over = account.poll_votes(message), message.get("umfrage_ende") is not None
        open_ = bool(mid) and account.can_vote(cid, message)
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, width_request=WIDTH,
                       css_classes=["lichat-bubble", "lichat-poll", "lichat-mine" if mine else "lichat-theirs"])
        card.append(self._poll_line(poll["frage"], "lichat-poll-question"))
        card.append(self._poll_line("Umfrage beendet" if over else "Mehrere Antworten möglich" if poll["mehrfach"] else "Eine Antwort möglich",
                                    "lichat-poll-small"))
        card.options = []
        for number, answer in enumerate(poll["antworten"]):
            who = [name for name, chosen in counted.items() if number in chosen]
            chosen = account.username in who
            row = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
            line = Gtk.Box(spacing=8)
            line.append(Gtk.Label(label="✓" if chosen else "", valign=Gtk.Align.CENTER,
                                  css_classes=["lichat-poll-mark"] + (["lichat-poll-square"] if poll["mehrfach"] else []) + (["lichat-poll-chosen"] if chosen else [])))
            words = self._poll_line(answer)
            words.set_hexpand(True)
            line.append(words)
            line.append(Gtk.Label(label=str(len(who)), css_classes=["lichat-poll-count"], valign=Gtk.Align.CENTER))
            row.append(line)
            row.append(Gtk.ProgressBar(fraction=len(who) / max(1, len(counted)), css_classes=["lichat-poll-bar"], accessible_role=Gtk.AccessibleRole.PRESENTATION))
            button = Gtk.Button(child=row, css_classes=["flat", "lichat-poll-answer"], sensitive=open_,
                                tooltip_text=", ".join(self._poll_name(n) for n in who) or None)
            _said(button, f"{answer}, {votes_text(len(who))}" + (", von dir gewählt" if chosen else ""))
            button.connect("clicked", lambda _b, n=number: self.poll_clicked(cid, mid, n))
            card.options.append(button)
            card.append(button)
        seen = Gtk.Button(label=people_text(len(counted)), css_classes=["flat", "lichat-poll-seen"], sensitive=bool(counted),
                          tooltip_text="Zeigen, wer was gewählt hat")
        seen.connect("clicked", lambda *_: self.show_votes(cid, mid))
        card.append(seen)
        if untold := self.poll_untold(cid, message):
            card.append(self._poll_line(untold, "lichat-poll-small"))
        if self.poll_focus and self.poll_focus[0] == mid:
            # The card was built anew because of a click on it: the keyboard stays where it was.
            number, self.poll_focus = self.poll_focus[1], None
            GLib.idle_add(lambda: (card.options[number].get_root() and card.options[number].grab_focus(), False)[1])
        if self.poll_votes and self.poll_votes[0] == mid:
            GLib.idle_add(self.fill_votes)
        # wrapped answers would ask for one long line
        return Adw.Clamp(child=card, maximum_size=WIDTH + 20, tightening_threshold=WIDTH + 20, margin_top=2, halign=Gtk.Align.END if mine else Gtk.Align.START)

    def poll_untold(self, cid, message):
        """41729119: said below the card, once a try did not get through."""
        waits = self.account.still_here(cid, message["mid"]) if message.get("mid") and message["mid"] not in self.polls_going else ()
        return "Das Ende ist noch nicht bei den anderen." if "umfrage_ende" in waits else "Deine Stimme ist noch nicht bei den anderen." if "stimme" in waits else None

    def poll_goes(self, mid, job, done):
        self.polls_going = (*self.polls_going, mid)

        def over(_answer, error):
            going = list(self.polls_going)
            going.remove(mid)
            self.polls_going = tuple(going)
            done(error)
        self.worker.do(job, over)

    @staticmethod
    def _poll_line(text, *css):
        return Gtk.Label(label=text, wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR, max_width_chars=30, xalign=0, css_classes=list(css))

    def _poll_name(self, name):
        return "Du" if name == self.account.username else self.account.display(name)

    def poll_clicked(self, cid, mid, number):
        account = self.account
        try:
            vote = account.choose(cid, mid, number)
        except ValueError as error:
            self.show_notice(str(error))
            self.show_conversation()
            return
        self.poll_focus = mid, number
        self.set_focus(None)                # off the button before it goes

        def done(error):
            self.show_notice(error)
            if error:
                self.show_conversation()
        self.poll_goes(mid, lambda: account.send_vote(cid, mid, vote), done)
        self.show_conversation()            # shows at once, the network takes its time

    # ------------------------------------------------------------------------------------------ who chose what

    def show_votes(self, cid, mid):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14, margin_start=16, margin_end=16, margin_top=4, margin_bottom=16)
        dialog = Adw.Dialog(title="Ergebnis", content_width=380, content_height=440)
        page = Adw.ToolbarView(content=Gtk.ScrolledWindow(child=box, hscrollbar_policy=Gtk.PolicyType.NEVER, vexpand=True))
        page.add_top_bar(Adw.HeaderBar())
        dialog.set_child(page)
        dialog.connect("closed", lambda *_: setattr(self, "poll_votes", None))
        self.poll_votes = mid, cid, box, dialog
        self.fill_votes()
        dialog.present(self)

    def fill_votes(self):
        """Also while it is open: a new vote shows there."""
        if not self.poll_votes:
            return False
        mid, cid, box, dialog = self.poll_votes
        while box.get_first_child():
            box.remove(box.get_first_child())
        message = self.account.find_message(cid, mid) if cid in self.account.chats else None
        if message is None or not message.get("umfrage"):
            dialog.force_close()            # called back or deleted
            return False
        counted = self.account.poll_votes(message)
        box.append(self._poll_line(message["umfrage"]["frage"], "title-4"))
        for number, answer in enumerate(message["umfrage"]["antworten"]):
            who = sorted((self._poll_name(n) for n, chosen in counted.items() if number in chosen), key=lambda n: (n != "Du", n.lower()))
            part = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
            line = Gtk.Box(spacing=8)
            words = self._poll_line(answer, "heading")
            words.set_hexpand(True)
            line.append(words)
            line.append(Gtk.Label(label=votes_text(len(who)), css_classes=["dim-label"], valign=Gtk.Align.START))
            part.append(line)
            if who:
                people = Gtk.ListBox(css_classes=["boxed-list"], selection_mode=Gtk.SelectionMode.NONE)
                for name in who:
                    people.append(Adw.ActionRow(title=GLib.markup_escape_text(name), activatable=False))
                part.append(people)
            box.append(part)
        return False

    # ------------------------------------------------------------------------------------------ ending

    def ask_end_poll(self, cid, message):
        dialog = Adw.AlertDialog(heading="Umfrage beenden?", body="Danach kann niemand mehr abstimmen. Das lässt sich nicht zurücknehmen.")
        dialog.add_response("abbrechen", "Abbrechen")
        dialog.add_response("ok", "Beenden")
        dialog.set_response_appearance("ok", Adw.ResponseAppearance.DESTRUCTIVE)
        dialog.set_close_response("abbrechen")
        dialog.set_default_response("abbrechen")          # Enter never removes anything
        account, mid = self.account, message["mid"]

        def answered(_d, response):
            if response == "ok":
                self.poll_goes(mid, lambda: account.end_poll(cid, mid, changed=lambda: GLib.idle_add(lambda: (self.show_conversation(), False)[1])),
                               lambda error: (self.show_notice(error), self.show_conversation()))
        dialog.connect("response", answered)
        self.poll_ending = dialog
        dialog.present(self)

    def make_poll(self):
        self.poll_maker = PollMaker(self, self.current)


class PollMaker:
    """The question, the answers (a new line comes by itself, up to twelve), several or one. What was typed stays for this
    conversation until it is sent or LiChat ends."""

    def __init__(self, win, cid):
        self.win, self.cid, self.rows = win, cid, []
        win.poll_drafts = getattr(win, "poll_drafts", {})
        question, answers, several = win.poll_drafts.get(cid) or ("", [], False)
        self.dialog = Adw.Dialog(title="Neue Umfrage", content_width=420, content_height=520, css_classes=["lichat-poll-maker"])
        self.dialog.connect("closed", self.closed)
        page, bar = Adw.ToolbarView(), Adw.HeaderBar(show_end_title_buttons=False, show_start_title_buttons=False)
        cancel = Gtk.Button(label="Abbrechen")
        cancel.connect("clicked", lambda *_: self.dialog.close())
        bar.pack_start(cancel)
        self.send = Gtk.Button(label="Senden", css_classes=["suggested-action"])
        self.send.connect("clicked", lambda *_: self.publish())
        bar.pack_end(self.send)
        page.add_top_bar(bar)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16, margin_start=16, margin_end=16, margin_top=8, margin_bottom=16)
        ask = Gtk.ListBox(css_classes=["boxed-list"], selection_mode=Gtk.SelectionMode.NONE)
        self.question = self.entry("Frage", umfrage.QUESTION, question)
        ask.append(self.question)
        box.append(ask)
        self.list = Gtk.ListBox(css_classes=["boxed-list"], selection_mode=Gtk.SelectionMode.NONE)
        box.append(self.list)
        more = Gtk.ListBox(css_classes=["boxed-list"], selection_mode=Gtk.SelectionMode.NONE)
        self.several = Adw.SwitchRow(title="Mehrere Antworten erlauben", active=several)
        more.append(self.several)
        box.append(more)
        self.note = Gtk.Label(wrap=True, xalign=0, css_classes=["dim-label", "caption"])
        box.append(self.note)
        for answer in answers:
            self.add(answer)
        while len(self.rows) < 2:
            self.add()
        page.set_content(Gtk.ScrolledWindow(child=box, hscrollbar_policy=Gtk.PolicyType.NEVER, vexpand=True))
        self.dialog.set_child(page)
        self.dialog.set_focus(self.question)
        self.look()
        self.dialog.present(win)

    def entry(self, title, most, text=""):
        row = Adw.EntryRow(title=title, text=text, max_length=most)
        row.connect("changed", self.look)
        row.connect("entry-activated", self.next)
        return row

    def add(self, text=""):
        row = self.entry(f"Antwort {len(self.rows) + 1}", umfrage.ANSWER, text)
        self.rows.append(row)
        self.list.append(row)

    def next(self, row):
        """Enter: on to the next line, like Tab."""
        lines = [self.question, *self.rows]
        at = lines.index(row) + 1
        if at < len(lines):
            lines[at].grab_focus()

    def poll(self):
        def line(row):
            return " ".join(row.get_text().split())          # pasted line breaks become blanks
        return umfrage.made(line(self.question), [line(r) for r in self.rows], self.several.get_active())

    def look(self, *_):
        if self.rows and self.rows[-1].get_text().strip() and len(self.rows) < umfrage.ANSWERS[1]:
            self.add()
        problem = None
        try:
            self.poll()
        except umfrage.PollError as error:
            problem = str(error)
        self.send.set_sensitive(problem is None)
        # what is simply not filled in yet needs no telling off
        started = self.question.get_text().strip() and sum(bool(r.get_text().strip()) for r in self.rows) >= 2
        self.note.set_label(f"{problem}." if problem and started else "Alle im Gespräch sehen, wer was gewählt hat.")

    def closed(self, *_):
        answers = [r.get_text() for r in self.rows if r.get_text().strip()]
        if self.question.get_text().strip() or answers:
            self.win.poll_drafts[self.cid] = self.question.get_text(), answers, self.several.get_active()
        else:
            self.win.poll_drafts.pop(self.cid, None)
        self.win.poll_maker = None

    def publish(self):
        win, account, cid = self.win, self.win.account, self.cid
        try:
            poll = self.poll()
        except umfrage.PollError:
            return
        self.question.set_text("")
        for row in self.rows:
            row.set_text("")
        self.dialog.close()

        def shown():
            GLib.idle_add(lambda: (win.fill_list(), win.show_conversation(), win.scroll_down(), False)[-1])
        win.keep_and_send(cid, lambda: account.send_poll(cid, poll, changed=shown, defer=True),
                          lambda _r, error: (win.show_notice(error), win.fill_list(), win.show_conversation()))
