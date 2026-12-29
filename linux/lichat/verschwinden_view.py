"""Messages that vanish, in the window (verschwinden.py, f145, 8725fd42): the setting in a conversation's info, the clock beside its name and at every
bubble, and that they go when their time is over. The words are those of Android (ui/VerschwindenView.kt)."""

import time

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib, Gtk  # noqa: E402

from . import verschwinden  # noqa: E402

ABOUT = "Neue Nachrichten verschwinden bei allen. Die Zeit läuft bei dir ab dem Senden, bei den anderen ab dem Lesen. Schon Geschriebenes bleibt."
HONEST = "Wer mitliest, kann Nachrichten trotzdem abfotografieren oder kopieren."
NOT_MINE = "Ändern dürfen das in dieser Gruppe nur die Verwalter."
CLOCK = "preferences-system-time-symbolic"


class VanishUI:
    """Part of the window."""

    vanish_dialog = None
    vanish_busy = vanish_again = False

    # ------------------------------------------------------------------------------------------ the setting

    def vanish_entry(self, cid, popdown):
        """In the conversation's info: what is set, a click opens the choice."""
        button = Gtk.Button(label=f"Verschwindende Nachrichten: {verschwinden.words(self.account.vanish_after(cid))} …", css_classes=["flat"], halign=Gtk.Align.START)
        button.connect("clicked", lambda *_: (popdown(), self.show_vanish(cid)))
        return button

    def show_vanish(self, cid):
        page = self.vanish_page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14, margin_start=18, margin_end=18, margin_top=6, margin_bottom=24)
        view = Adw.ToolbarView(content=Gtk.ScrolledWindow(child=page, hscrollbar_policy=Gtk.PolicyType.NEVER, propagate_natural_height=True))
        view.add_top_bar(Adw.HeaderBar())
        dialog = self.vanish_dialog = Adw.Dialog(title="Verschwindende Nachrichten", content_width=420, child=view)
        self.vanish_cid, self.vanish_waits, self.vanish_said, self.vanish_drawn = cid, False, "", None
        dialog.connect("closed", lambda d: self.vanish_dialog is d and setattr(self, "vanish_dialog", None))
        self.draw_vanish()
        dialog.present(self)

    def vanish_now(self):
        account, cid = self.account, self.vanish_cid
        if cid not in account.chats or account.chats[cid].get("removed"):
            return None
        return account.vanish_after(cid), account.may(cid, "benennen"), account.not_vanishing(cid), bool(account.chats[cid].get("verschwinden_schuldig"))

    def vanish_look(self):
        """With every news: somebody else may have changed it, or somebody's new LiChat said that it knows it."""
        if self.vanish_dialog is not None and not self.vanish_waits and self.vanish_now() != self.vanish_drawn:
            self.draw_vanish()

    def draw_vanish(self):
        page, now = self.vanish_page, self.vanish_now()
        self.vanish_drawn = now
        while (child := page.get_first_child()) is not None:
            page.remove(child)
        if now is None:                      # left or thrown out meanwhile
            self.vanish_dialog.close()
            return
        seconds, may, later, owed = now
        account = self.account
        text = lambda words, *css: page.append(Gtk.Label(label=words, wrap=True, xalign=0, css_classes=list(css) or ["lichat-subtitle"]))
        text(ABOUT)
        if self.vanish_said:
            text(self.vanish_said, "error")
        rows, first = Gtk.ListBox(css_classes=["boxed-list"], selection_mode=Gtk.SelectionMode.NONE, sensitive=may), None
        self.vanish_choices = {}
        for one in (*verschwinden.CHOICES, *(() if seconds in verschwinden.CHOICES else (seconds,))):
            check = Gtk.CheckButton(active=one == seconds, group=first, valign=Gtk.Align.CENTER)
            first = first or check
            row = Adw.ActionRow(title=verschwinden.words(one), activatable_widget=check)
            row.add_prefix(check)
            check.update_property([Gtk.AccessibleProperty.LABEL], [verschwinden.words(one)])
            check.connect("toggled", lambda c, s=one: c.get_active() and self.choose_vanish(s))
            self.vanish_choices[one] = check
            rows.append(row)
        page.append(rows)
        if owed:
            text(verschwinden.LATER)
        if not may:
            text(NOT_MINE)
        others = [account.display(n) for n in later if n != account.username]
        if later and not owed:                # with the connection they may answer at once
            text(verschwinden.not_yet(others, own=account.username in later))
        if len(others) > 1 and not owed:
            text(f"Ein neueres LiChat brauchen: {', '.join(others)}")
        text(HONEST)
        notes = 2 * (not may) + 2 * owed + 3 * bool(later) + 2 * (len(others) > 1) + 2 * bool(self.vanish_said)
        self.vanish_dialog.set_content_height(470 + 18 * notes + 55 * max(0, len(self.vanish_choices) - 5))          # a dialog does not grow with what is in it

    def choose_vanish(self, seconds):
        """Shown at once; the page stands still until the server has it. If that fails, it says so and shows what is true."""
        account, cid, dialog = self.account, self.vanish_cid, self.vanish_dialog
        if self.vanish_waits or seconds == account.vanish_after(cid):
            return
        self.vanish_waits, self.vanish_said = True, ""
        self.vanish_page.set_sensitive(False)

        def done(_result, error):
            if self.vanish_dialog is dialog and dialog is not None:
                self.vanish_waits, self.vanish_said = False, error or ""
                self.vanish_page.set_sensitive(True)
                self.draw_vanish()
            else:
                self.show_notice(error)
            self.fill_list()
            self.show_conversation()
        self.worker.do(lambda: account.set_vanish(cid, seconds), done)

    # ------------------------------------------------------------------------------------------ the clock

    def vanish_title(self, label, cid):
        """The name above the conversation, with a clock beside it while it is on."""
        seconds = self.account.vanish_after(cid)
        if not seconds:
            return label
        said = f"Verschwindende Nachrichten: {verschwinden.words(seconds)}"
        line = Gtk.Box(spacing=5, halign=Gtk.Align.CENTER, tooltip_text=said)
        clock = Gtk.Image(icon_name=CLOCK, pixel_size=12, css_classes=["lichat-subtitle"])
        clock.update_property([Gtk.AccessibleProperty.LABEL], [said])
        line.append(label)
        line.append(clock)
        return line

    def vanish_line(self, message, mine, faces):
        """Under a bubble: how long it stays."""
        line = Gtk.Box(spacing=3, halign=Gtk.Align.END if mine else Gtk.Align.START, css_classes=["lichat-meta"], margin_start=30 if faces and not mine else 0)          # under the bubble, not under the picture beside it
        line.append(Gtk.Image(icon_name=CLOCK, pixel_size=10))
        label = Gtk.Label(css_classes=["lichat-meta"])
        line.append(label)

        def tell():
            words = verschwinden.left(message, time.time())
            if label.get_label() != words:
                label.set_label(words)
                line.update_property([Gtk.AccessibleProperty.LABEL], [f"Verschwindet: {words}"])
        tell()
        line.vanish_tell = tell
        return line

    def vanish_older_words(self, cid, message):
        """Below the line that it was switched on, as long as somebody's LiChat may be too old for it."""
        if not message.get("system") or message.get("anruf") or "verschwindende Nachrichten eingeschaltet" not in message.get("text", ""):
            return ""
        line, words = self.account.vanish_older(cid)
        return words if line is message else ""

    def vanish_lines(self):
        """What is left, at the bubbles that are there: only these few words change."""
        for _state, block in self.blocks.values():
            line = getattr(block, "vanishes", None)
            if line is not None:
                line.vanish_tell()

    # ------------------------------------------------------------------------------------------ over

    def vanish_soon(self):
        """When one is due, or one of mine has gone out: beside the window, the history is written. What waits to be read is not looked at, its time
        begins with mark_read."""
        account, now = self.account, time.time()
        if account is None:
            return
        def to_do(m):
            return m["weg_um"] <= now if "weg_um" in m else verschwinden.begins(m, account.username, False, now, account.calling(m)) is not None
        if not any(m.get("frist") and to_do(m) for chat in list(account.chats.values()) for m in list(chat["messages"])):
            return
        if self.vanish_busy:
            self.vanish_again = True
            return
        self.vanish_busy = True
        playing = self.voice["mid"] if self.voice is not None else None

        def job():
            before = {m["mid"]: m.get("weg_um") for chat in list(account.chats.values()) for m in list(chat["messages"]) if m.get("frist") and m.get("mid")}
            gone = account.vanish_due(playing=playing)
            after = {m["mid"]: m.get("weg_um") for chat in list(account.chats.values()) for m in list(chat["messages"]) if m.get("frist") and m.get("mid")}
            return gone, set(before) - set(after), before != after

        def done(result, error):
            self.vanish_busy = False
            if self.account is not account:
                return
            if result is not None:
                self.vanished(*result)
            if self.vanish_again:
                self.vanish_again = False
                self.vanish_soon()
        self.worker.wait(job, done)

    def vanished(self, gone, mids, changed):
        """[gone]: the conversations; [mids]: the messages. Nothing of them stays in the window."""
        if gone:
            for held in (self.reply_to, self.editing):
                if held is not None and held.get("mid") in mids:
                    self.end_reply()
                    break
            kept = {(m.get("anhang") or {}).get("id") for chat in list(self.account.chats.values()) for m in list(chat["messages"])}
            for key in [k for k in self.full_images if k not in kept]:
                self.full_images.pop(key)
                self.gif_data.pop(key, None)
            viewer = getattr(self, "viewer", None)
            if viewer is not None and viewer.message.get("mid") in mids:
                viewer.close()
            for cid in gone:
                if self.get_application() and not self.account.unread(cid):
                    self.get_application().withdraw_notification(f"lichat-{cid}")
            self.fill_list()
        if self.current in gone or changed and self.current is not None:
            self.show_conversation()
        self.expiry_clock()                  # not look_for_expired: what waits for being read would have it start over and over
